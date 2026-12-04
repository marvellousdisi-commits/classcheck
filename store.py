"""Saving class reports so teachers can track progress over time.

The app uses a Neon (Postgres) database through SQLAlchemy.
SqliteDB is a stand-in used for testing on a computer without a database.
"""
import hashlib
import hmac
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager

TABLES = [
    """CREATE TABLE IF NOT EXISTS cc_classes (
        id {pk},
        name TEXT NOT NULL,
        name_key TEXT NOT NULL,
        pin_hash TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (name_key, pin_hash))""",
    """CREATE TABLE IF NOT EXISTS cc_tests (
        id {pk},
        class_id INTEGER NOT NULL REFERENCES cc_classes(id) ON DELETE CASCADE,
        question TEXT NOT NULL,
        summary TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS cc_results (
        id {pk},
        test_id INTEGER NOT NULL REFERENCES cc_tests(id) ON DELETE CASCADE,
        student TEXT NOT NULL,
        status TEXT NOT NULL,
        mistake TEXT,
        misconception TEXT,
        wrong_step TEXT,
        note TEXT)""",
    """CREATE TABLE IF NOT EXISTS cc_teachers (
        id {pk},
        full_name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        school TEXT DEFAULT '',
        plan TEXT DEFAULT 'free',
        plan_until TEXT DEFAULT '',
        failed_logins INTEGER DEFAULT 0,
        locked_until TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS cc_usage (
        teacher_id INTEGER NOT NULL,
        month TEXT NOT NULL,
        scripts INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (teacher_id, month))""",
    """CREATE TABLE IF NOT EXISTS cc_counters (
        day TEXT NOT NULL,
        name TEXT NOT NULL,
        count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (day, name))""",
    """CREATE TABLE IF NOT EXISTS cc_payments (
        reference TEXT PRIMARY KEY,
        teacher_id INTEGER NOT NULL,
        amount INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        paid_at TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
]


# ---------- Database connections ----------
class SqlAlchemyDB:
    """Connection to the real database (Neon Postgres)."""
    pk = "SERIAL PRIMARY KEY"

    def __init__(self, url):
        from sqlalchemy import create_engine, text
        self._text = text
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg2://" + url[len("postgresql://"):]
        # Some database drivers can't handle Neon's channel_binding setting; sslmode=require still keeps it secure
        url = url.replace("&channel_binding=require", "").replace("channel_binding=require&", "").replace("?channel_binding=require", "")
        # pool_pre_ping reconnects if Neon put the database to sleep
        self.engine = create_engine(url, pool_pre_ping=True, pool_recycle=300)

    def rows(self, sql, params=None):
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(self._text(sql), params or {})]

    @contextmanager
    def transaction(self):
        with self.engine.begin() as conn:
            yield _Tx(lambda sql, p: conn.execute(self._text(sql), p or {}))


class SqliteDB:
    """Local stand-in with the same methods, used for testing."""
    pk = "INTEGER PRIMARY KEY AUTOINCREMENT"

    def __init__(self, path=":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")

    def rows(self, sql, params=None):
        return [dict(r) for r in self.conn.execute(sql, params or {}).fetchall()]

    @contextmanager
    def transaction(self):
        with self.conn:
            yield _Tx(lambda sql, p: self.conn.execute(sql, p or {}))


class _Tx:
    def __init__(self, execute):
        self._execute = execute

    def run(self, sql, params=None):
        self._execute(sql, params)

    def insert(self, sql, params=None):
        """Run an INSERT ... RETURNING id and give back the new id."""
        return self._execute(sql, params).fetchone()[0]

    def count(self, sql, params=None):
        """Run an UPDATE and give back how many rows it changed."""
        return self._execute(sql, params).rowcount

    def one(self, sql, params=None):
        """Run a SELECT and give back the first row (or None)."""
        row = self._execute(sql, params).fetchone()
        if row is None:
            return None
        return dict(row._mapping) if hasattr(row, "_mapping") else dict(row)


def create_tables(db):
    with db.transaction() as tx:
        for table in TABLES:
            tx.run(table.format(pk=db.pk))
    add_email_keys(db)
    # Classes created before accounts existed get a teacher_id column added
    try:
        with db.transaction() as tx:
            tx.run("ALTER TABLE cc_classes ADD COLUMN teacher_id INTEGER")
    except Exception:
        pass  # the column is already there


# ---------- Classes and PINs ----------
def clean_name(name):
    return " ".join(str(name).split())


def name_key(name):
    return clean_name(name).lower()


def valid_pin(pin):
    return str(pin).isdigit() and 4 <= len(str(pin)) <= 8


def hash_pin(name, pin):
    """The PIN is never stored, only a scrambled version of it."""
    return hashlib.sha256(f"classcheck:{name_key(name)}:{pin}".encode()).hexdigest()


def find_class(db, name, pin):
    found = db.rows("SELECT id, name FROM cc_classes WHERE name_key = :k AND pin_hash = :h",
                    {"k": name_key(name), "h": hash_pin(name, pin)})
    return found[0] if found else None


def name_taken(db, name):
    return db.rows("SELECT COUNT(*) AS n FROM cc_classes WHERE name_key = :k", {"k": name_key(name)})[0]["n"] > 0


def create_class(db, name, pin):
    with db.transaction() as tx:
        new_id = tx.insert("INSERT INTO cc_classes (name, name_key, pin_hash) VALUES (:n, :k, :h) RETURNING id",
                           {"n": clean_name(name), "k": name_key(name), "h": hash_pin(name, pin)})
    return {"id": new_id, "name": clean_name(name)}


# ---------- Saving and loading reports ----------
def result_status(r):
    if not r.get("readable"):
        return "review"
    if r.get("final_answer_correct") and not r.get("mistake"):
        return "correct"
    return "support"


def save_report(db, class_id, report):
    """Save one marked test (question, summary and every student's result)."""
    groups = (report.get("groups") or {}).get("groups") or []
    group_of = {student: g.get("misconception", "") for g in groups for student in g.get("students", [])}
    with db.transaction() as tx:
        test_id = tx.insert(
            "INSERT INTO cc_tests (class_id, question, summary) VALUES (:c, :q, :s) RETURNING id",
            {"c": class_id, "q": report["question"], "s": (report.get("groups") or {}).get("summary", "")})
        for r in report["results"]:
            status = result_status(r)
            tx.run(
                "INSERT INTO cc_results (test_id, student, status, mistake, misconception, wrong_step, note) "
                "VALUES (:t, :st, :ss, :m, :g, :w, :n)",
                {"t": test_id, "st": r["name"], "ss": status,
                 "m": r.get("mistake", "") if status == "support" else "",
                 "g": (group_of.get(r["name"]) or r.get("mistake", "")) if status == "support" else "",
                 "w": r.get("first_wrong_step", ""), "n": r.get("explanation", "")})
    return test_id


def load_history(db, class_id):
    """All saved tests for a class, oldest first, each with its students' results."""
    tests = db.rows("SELECT id, question, summary, created_at FROM cc_tests WHERE class_id = :c "
                    "ORDER BY created_at, id", {"c": class_id})
    results = db.rows("SELECT r.test_id, r.student, r.status, r.mistake, r.misconception, r.wrong_step "
                      "FROM cc_results r JOIN cc_tests t ON t.id = r.test_id WHERE t.class_id = :c "
                      "ORDER BY r.id", {"c": class_id})
    by_test = {}
    for r in results:
        by_test.setdefault(r["test_id"], []).append(r)
    return [{"id": t["id"], "question": t["question"], "summary": t["summary"] or "",
             "date": t["created_at"], "results": by_test.get(t["id"], [])} for t in tests]


def delete_test(db, class_id, test_id):
    with db.transaction() as tx:
        tx.run("DELETE FROM cc_results WHERE test_id IN (SELECT id FROM cc_tests WHERE id = :t AND class_id = :c)",
               {"t": test_id, "c": class_id})
        tx.run("DELETE FROM cc_tests WHERE id = :t AND class_id = :c", {"t": test_id, "c": class_id})


# ---------- Teacher accounts ----------
MAX_TRIES = 5            # wrong passwords before the account is locked
LOCK_MINUTES = 15


class AccountError(Exception):
    """A problem the teacher can fix, with a message to show them."""


def now_utc():
    return datetime.now(timezone.utc)


def normalize_email(email):
    return str(email).strip().lower()


def email_key(email):
    """The 'real' mailbox behind an email, so one person can't make many accounts with tricks.

    tosin+1@gmail.com, t.osin@gmail.com and tosin@googlemail.com all reach tosin@gmail.com.
    """
    email = normalize_email(email)
    local, _, domain = email.rpartition("@")
    local = local.split("+")[0]
    if domain in ("gmail.com", "googlemail.com"):
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def add_email_keys(db):
    """Accounts made before the Gmail fix get their email_key filled in."""
    try:
        with db.transaction() as tx:
            tx.run("ALTER TABLE cc_teachers ADD COLUMN email_key TEXT")
    except Exception:
        pass  # the column is already there
    for row in db.rows("SELECT id, email FROM cc_teachers WHERE email_key IS NULL OR email_key = ''"):
        with db.transaction() as tx:
            tx.run("UPDATE cc_teachers SET email_key = :k WHERE id = :i", {"k": email_key(row["email"]), "i": row["id"]})
    try:
        with db.transaction() as tx:
            tx.run("CREATE UNIQUE INDEX IF NOT EXISTS cc_teachers_email_key ON cc_teachers (email_key)")
    except Exception:
        pass  # two old accounts share a mailbox; the check in create_teacher still blocks new ones


def valid_email(email):
    return re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalize_email(email)) is not None


def hash_password(password):
    """Scramble a password with a random salt. The real password is never stored."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2_sha256$200000${salt.hex()}${digest.hex()}"


def check_password(password, stored):
    try:
        _, rounds, salt, digest = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(test.hex(), digest)
    except Exception:
        return False


TEACHER_FIELDS = "id, full_name, email, school, plan, plan_until"


def create_teacher(db, full_name, email, password, school=""):
    full_name, email = clean_name(full_name), normalize_email(email)
    if not full_name:
        raise AccountError("Enter your full name.")
    if not valid_email(email) or email_key(email).startswith("@"):
        raise AccountError("Enter a valid email address.")
    if len(password) < 8:
        raise AccountError("Use a password of at least 8 characters.")
    if db.rows("SELECT id FROM cc_teachers WHERE email = :e OR email_key = :k", {"e": email, "k": email_key(email)}):
        raise AccountError("An account with this email already exists. Log in instead.")
    with db.transaction() as tx:
        tx.run("INSERT INTO cc_teachers (full_name, email, email_key, password_hash, school) "
               "VALUES (:n, :e, :k, :p, :s)",
               {"n": full_name, "e": email, "k": email_key(email), "p": hash_password(password),
                "s": clean_name(school)})
    return get_teacher_by_email(db, email)


def get_teacher(db, teacher_id):
    found = db.rows(f"SELECT {TEACHER_FIELDS} FROM cc_teachers WHERE id = :i", {"i": teacher_id})
    return found[0] if found else None


def _match_email(db, fields, email):
    """Find an account by the exact email first, then by its real mailbox (t.osin@gmail.com finds tosin@gmail.com)."""
    found = db.rows(f"SELECT {fields} FROM cc_teachers WHERE email = :e", {"e": normalize_email(email)})
    if not found:
        found = db.rows(f"SELECT {fields} FROM cc_teachers WHERE email_key = :k", {"k": email_key(email)})
    return found[0] if len(found) == 1 else None


def get_teacher_by_email(db, email):
    return _match_email(db, TEACHER_FIELDS, email)


def log_in(db, email, password, now=None):
    """Return the teacher if the email and password match. Locks the account after 5 wrong tries."""
    now = now or now_utc()
    t = _match_email(db, "id, password_hash, failed_logins, locked_until", email)
    if t is None:
        raise AccountError("Wrong email or password.")
    if t["locked_until"]:
        until = datetime.fromisoformat(t["locked_until"])
        if until > now:
            minutes = max(1, round((until - now).total_seconds() / 60))
            raise AccountError(f"Too many wrong attempts. Try again in {minutes} minute(s).")
    if check_password(password, t["password_hash"]):
        with db.transaction() as tx:
            tx.run("UPDATE cc_teachers SET failed_logins = 0, locked_until = '' WHERE id = :i", {"i": t["id"]})
        return get_teacher(db, t["id"])
    tries = (t["failed_logins"] or 0) + 1
    with db.transaction() as tx:
        if tries >= MAX_TRIES:
            tx.run("UPDATE cc_teachers SET failed_logins = 0, locked_until = :u WHERE id = :i",
                   {"u": (now + timedelta(minutes=LOCK_MINUTES)).isoformat(), "i": t["id"]})
        else:
            tx.run("UPDATE cc_teachers SET failed_logins = :f WHERE id = :i", {"f": tries, "i": t["id"]})
    if tries >= MAX_TRIES:
        raise AccountError(f"Too many wrong attempts. Your account is locked for {LOCK_MINUTES} minutes.")
    raise AccountError(f"Wrong email or password. {MAX_TRIES - tries} attempt(s) left before a short lock.")


def update_profile(db, teacher_id, full_name, school):
    if not clean_name(full_name):
        raise AccountError("Enter your full name.")
    with db.transaction() as tx:
        tx.run("UPDATE cc_teachers SET full_name = :n, school = :s WHERE id = :i",
               {"n": clean_name(full_name), "s": clean_name(school), "i": teacher_id})


def set_plan(db, teacher_id, plan, until_iso):
    with db.transaction() as tx:
        tx.run("UPDATE cc_teachers SET plan = :p, plan_until = :u WHERE id = :i",
               {"p": plan, "u": until_iso, "i": teacher_id})


# ---------- Classes that belong to a teacher ----------
def teacher_classes(db, teacher_id):
    return db.rows("SELECT id, name FROM cc_classes WHERE teacher_id = :t ORDER BY name", {"t": teacher_id})


def create_teacher_class(db, teacher_id, name):
    name = clean_name(name)
    if not name:
        raise AccountError("Enter a class name, for example SS2 Gold.")
    if any(name_key(c["name"]) == name_key(name) for c in teacher_classes(db, teacher_id)):
        raise AccountError(f"You already have a class called {name}.")
    with db.transaction() as tx:
        new_id = tx.insert(
            "INSERT INTO cc_classes (name, name_key, pin_hash, teacher_id) VALUES (:n, :k, :h, :t) RETURNING id",
            {"n": name, "k": name_key(name), "h": f"teacher:{teacher_id}", "t": teacher_id})
    return {"id": new_id, "name": name}


def class_belongs_to(db, class_id, teacher_id):
    return bool(db.rows("SELECT id FROM cc_classes WHERE id = :c AND teacher_id = :t", {"c": class_id, "t": teacher_id}))


# ---------- Monthly usage (for the free limit) ----------
def scripts_used(db, teacher_id, month):
    found = db.rows("SELECT scripts FROM cc_usage WHERE teacher_id = :t AND month = :m", {"t": teacher_id, "m": month})
    return found[0]["scripts"] if found else 0


def add_usage(db, teacher_id, month, count):
    with db.transaction() as tx:
        tx.run("INSERT INTO cc_usage (teacher_id, month, scripts) VALUES (:t, :m, :n) "
               "ON CONFLICT (teacher_id, month) DO UPDATE SET scripts = cc_usage.scripts + :n",
               {"t": teacher_id, "m": month, "n": count})


# ---------- Payments for the monthly plan ----------
PLAN_DAYS = 30


def new_payment(db, teacher_id, reference, amount_kobo):
    """Note a payment attempt before sending the teacher to Paystack."""
    with db.transaction() as tx:
        tx.run("INSERT INTO cc_payments (reference, teacher_id, amount) VALUES (:r, :t, :a)",
               {"r": reference, "t": teacher_id, "a": int(amount_kobo)})


def cancel_payment(db, reference):
    """Paystack couldn't start the payment, so don't keep it waiting."""
    with db.transaction() as tx:
        tx.run("UPDATE cc_payments SET status = 'failed' WHERE reference = :r AND status = 'pending'",
               {"r": str(reference)})


def get_payment(db, reference):
    found = db.rows("SELECT reference, teacher_id, amount, status, paid_at FROM cc_payments WHERE reference = :r",
                    {"r": str(reference)})
    return found[0] if found else None


def pending_payments(db, teacher_id, limit=5):
    """The teacher's most recent unconfirmed payment attempts, newest first."""
    return db.rows("SELECT reference, teacher_id, amount, status FROM cc_payments "
                   "WHERE teacher_id = :t AND status = 'pending' ORDER BY created_at DESC LIMIT :n",
                   {"t": teacher_id, "n": int(limit)})


def complete_payment(db, reference, days=PLAN_DAYS, now=None):
    """Mark a payment as paid and give the teacher a month of the paid plan.

    Safe to call more than once: a payment only ever adds one month.
    Returns the new paid-until time, or None if the payment was already counted.
    """
    now = now or now_utc()
    with db.transaction() as tx:
        changed = tx.count("UPDATE cc_payments SET status = 'paid', paid_at = :p "
                           "WHERE reference = :r AND status = 'pending'",
                           {"p": now.isoformat(), "r": str(reference)})
        if not changed:
            return None
        payment = tx.one("SELECT teacher_id FROM cc_payments WHERE reference = :r", {"r": str(reference)})
        teacher = tx.one("SELECT plan, plan_until FROM cc_teachers WHERE id = :i", {"i": payment["teacher_id"]})
        start = now
        # Paying early adds the month on top of the time already paid for
        if teacher and teacher.get("plan") == "monthly" and str(teacher.get("plan_until") or "") > now.isoformat():
            start = datetime.fromisoformat(teacher["plan_until"])
        until = (start + timedelta(days=days)).isoformat()
        tx.run("UPDATE cc_teachers SET plan = 'monthly', plan_until = :u WHERE id = :i",
               {"u": until, "i": payment["teacher_id"]})
    return until


# ---------- Daily counters (guards that protect the Claude credits) ----------
def counter_value(db, day, name):
    found = db.rows("SELECT count FROM cc_counters WHERE day = :d AND name = :n", {"d": day, "n": name})
    return found[0]["count"] if found else 0


def add_to_counter(db, day, name, amount=1):
    with db.transaction() as tx:
        tx.run("INSERT INTO cc_counters (day, name, count) VALUES (:d, :n, :a) "
               "ON CONFLICT (day, name) DO UPDATE SET count = cc_counters.count + :a",
               {"d": day, "n": name, "a": int(amount)})
