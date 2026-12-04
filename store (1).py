"""Saving class reports so teachers can track progress over time.

The app uses a Neon (Postgres) database through SQLAlchemy.
SqliteDB is a stand-in used for testing on a computer without a database.
"""
import hashlib
import sqlite3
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


def create_tables(db):
    with db.transaction() as tx:
        for table in TABLES:
            tx.run(table.format(pk=db.pk))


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
