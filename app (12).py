import base64
import html
import io
import json
import re
from datetime import datetime, timedelta, timezone

import anthropic
import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

import payments
import progress
import store

MODEL = "claude-sonnet-5-5"
BLUE = "#1D4ED8"

# ---------- Page setup ----------
st.set_page_config(page_title="ClassCheck", layout="wide")

# ---------- Look and feel (white and blue, formal) ----------
STYLE = """
<style>
#MainMenu, footer, header {visibility: hidden;}
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"] {display: none;}
html, body, [class*="css"] {
    font-family: -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
.block-container {max-width: 1100px; padding-top: 2rem;}
.cc-header {
    border-bottom: 3px solid #1D4ED8;
    padding: 0.5rem 0 1rem 0;
    margin-bottom: 1.5rem;
}
.cc-brand {font-size: 1.9rem; font-weight: 700; color: #0B1F4D; letter-spacing: -0.01em;}
.cc-tagline {font-size: 1rem; color: #475569; margin-top: 0.2rem;}
.cc-section {
    display: flex; align-items: center; gap: 0.6rem;
    font-size: 1.1rem; font-weight: 600; color: #0B1F4D;
    margin: 1.2rem 0 0.4rem 0;
}
.cc-step {
    display: inline-flex; align-items: center; justify-content: center;
    width: 1.6rem; height: 1.6rem; border-radius: 50%;
    background: #1D4ED8; color: #FFFFFF; font-size: 0.85rem; font-weight: 600;
}
.cc-summary {
    background: #F1F5FB; border-left: 4px solid #1D4ED8;
    padding: 0.9rem 1rem; border-radius: 4px; color: #0F172A; margin: 0.5rem 0 1rem 0;
}
.cc-card-title {font-size: 1.05rem; font-weight: 600; color: #0B1F4D;}
.cc-badge {
    display: inline-block; margin-left: 0.5rem; padding: 0.1rem 0.6rem;
    border-radius: 999px; background: #E0E8FB; color: #1D4ED8;
    font-size: 0.8rem; font-weight: 600;
}
.cc-label {font-size: 0.8rem; font-weight: 600; color: #475569; text-transform: uppercase; letter-spacing: 0.04em;}
[data-testid="stMetric"] {
    background: #FFFFFF; border: 1px solid #D6DEEB; border-radius: 6px; padding: 0.8rem 1rem;
}
[data-testid="stMetricValue"] {color: #0B1F4D;}
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] p {color: #475569;}
[data-testid="stTable"] table {font-size: 0.9rem;}
[data-testid="stTable"] th {background: #F1F5FB; color: #0B1F4D; font-weight: 600;}
[data-testid="stTable"] td {vertical-align: top;}
.cc-bar-row {display: grid; grid-template-columns: minmax(180px, 38%) 1fr 2.5rem; align-items: center; gap: 0.8rem; margin: 0.5rem 0;}
.cc-bar-label {color: #0F172A; font-size: 0.95rem;}
.cc-bar-track {background: #EEF2F8; border-radius: 4px; height: 1.1rem;}
.cc-bar {background: #1D4ED8; height: 100%; border-radius: 4px;}
.cc-bar-count {font-weight: 600; color: #0B1F4D; text-align: right;}
.cc-classbar {display: flex; flex-wrap: wrap; align-items: center; gap: 0.4rem 1rem; background: #F1F5FB; border: 1px solid #D6DEEB; border-radius: 8px; padding: 0.7rem 1rem; color: #0F172A;}
.cc-classbar b {color: #0B1F4D;}
.cc-muted {color: #64748B;}
.cc-headline {font-size: 1.35rem; font-weight: 700; color: #0B1F4D; margin: 0.4rem 0 0.8rem 0;}
.cc-prog-row {display: grid; grid-template-columns: 4.2rem minmax(0, 1.2fr) minmax(0, 1fr) 8.5rem; align-items: center; gap: 0.8rem; margin: 0.55rem 0;}
.cc-prog-date {color: #475569; font-size: 0.9rem; white-space: nowrap;}
.cc-prog-q {color: #0F172A; font-size: 0.95rem;}
.cc-prog-n {font-weight: 600; color: #0B1F4D; text-align: right; white-space: nowrap; font-size: 0.9rem;}
.cc-atts {display: grid; gap: 0.6rem;}
.cc-att {border: 1px solid #D6DEEB; border-left: 4px solid #DC2626; border-radius: 6px; padding: 0.7rem 1rem; background: #FFFFFF;}
.cc-att-name {font-weight: 600; color: #0B1F4D;}
.cc-att-errors {color: #475569; font-size: 0.92rem; margin-top: 0.2rem;}
@media (max-width: 640px) {.cc-prog-row {grid-template-columns: 3.6rem minmax(0, 1fr) 6.5rem;} .cc-prog-row .cc-bar-track {grid-column: 1 / -1; grid-row: 2;}}
.cc-footer {color: #64748B; font-size: 0.85rem; border-top: 1px solid #D6DEEB; padding-top: 0.8rem; margin-top: 2rem;}
</style>
"""
st.markdown(STYLE, unsafe_allow_html=True)


def section(number, title):
    """A numbered section heading."""
    st.markdown(f'<div class="cc-section"><span class="cc-step">{number}</span>{title}</div>',
                unsafe_allow_html=True)


st.markdown(
    '<div class="cc-header"><div class="cc-brand">ClassCheck</div>'
    '<div class="cc-tagline">Class-wide error analysis for secondary school mathematics teachers</div></div>',
    unsafe_allow_html=True,
)

# ---------- Connect to Claude (the key is stored in Streamlit "Secrets") ----------
try:
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
except Exception:
    st.error("API key not found. Add ANTHROPIC_API_KEY in your Streamlit Secrets.")
    st.stop()

# ---------- Database for saved reports (Neon, key stored in Secrets as DATABASE_URL) ----------
@st.cache_resource(show_spinner=False)
def get_db():
    url = st.secrets.get("DATABASE_URL", "")
    if not url:
        return None
    db = store.SqlAlchemyDB(url)
    store.create_tables(db)
    return db


try:
    db = get_db()
    db_problem = ""
except Exception as error:
    db, db_problem = None, str(error)

# ---------- Payments (Paystack secret key stored in Secrets as PAYSTACK_SECRET_KEY) ----------
try:
    PAYSTACK_KEY = str(st.secrets.get("PAYSTACK_SECRET_KEY", "")).strip()
    APP_URL = str(st.secrets.get("APP_URL", "https://stepcheck-org.streamlit.app")).strip()
except Exception:
    PAYSTACK_KEY, APP_URL = "", "https://stepcheck-org.streamlit.app"

# ---------- Instructions for Claude ----------
CHECK_INSTRUCTIONS = """You are an experienced Nigerian secondary school maths teacher marking ONE student's script.
You will get the test question and the student's working (as a photo or as typed text).
Check the working step by step, then record your result with the record_check tool.

Rules:
- If you cannot clearly read the working, set readable to false. Never guess what is written.
- Skipping steps is fine if the maths is correct.
- Name the mistake in general terms (e.g. "Did not change sign when moving a term") so the same
  mistake gets the same name for different students.
- Write maths in plain text (e.g. 3x = 15), never LaTeX.
- Copy the student's name exactly as written on the script. If there is no name, leave it empty."""

CHECK_TOOL = {
    "name": "record_check",
    "description": "Record the result of checking one student's working.",
    "input_schema": {
        "type": "object",
        "properties": {
            "student_name": {"type": "string", "description": "The student's name as written on the script (usually at the top). Empty if no name is visible."},
            "readable": {"type": "boolean", "description": "False if the working cannot be clearly read."},
            "final_answer_correct": {"type": "boolean"},
            "first_wrong_step": {"type": "string", "description": "The exact step where the working first goes wrong. Empty if all correct."},
            "mistake": {"type": "string", "description": "Short general name for the mistake, max 8 words. Empty if correct."},
            "explanation": {"type": "string", "description": "One simple sentence: what went wrong, or what they did well."},
        },
        "required": ["readable", "final_answer_correct", "first_wrong_step", "mistake", "explanation"],
    },
}

READ_QUESTION_TOOL = {
    "name": "record_question",
    "description": "Record the maths question written or printed in the photo.",
    "input_schema": {
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "The full question exactly as written, in plain text (no LaTeX). Empty if it cannot be read."},
        },
        "required": ["question"],
    },
}

GROUP_INSTRUCTIONS = """You are helping a Nigerian secondary school maths teacher plan their next lesson.
You will get the test question and a list of students with the mistakes they made.
Group together students who made the same underlying mistake (misconception), even if it is worded differently,
then record the plan with the record_class_plan tool.

Rules:
- Order the groups from most students to fewest.
- Every student in the list must appear in exactly one group.
- Write maths in plain text (e.g. 3x = 15), never LaTeX."""

GROUP_TOOL = {
    "name": "record_class_plan",
    "description": "Record the class-wide grouping of mistakes and the re-teaching plan.",
    "input_schema": {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "description": "One sentence for the teacher about how the class did overall."},
            "groups": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "misconception": {"type": "string", "description": "Short name of the misconception, max 5 words (e.g. Sign not changed when moving)."},
                        "students": {"type": "array", "items": {"type": "string"}},
                        "why_it_happens": {"type": "string", "description": "One sentence on why students make this mistake."},
                        "reteach_tip": {"type": "string", "description": "2-3 sentences on how to re-teach this in 5 minutes, with a simple everyday Nigerian example."},
                        "practice_questions": {"type": "array", "items": {"type": "string"}, "description": "Three short practice questions that target this mistake."},
                    },
                    "required": ["misconception", "students", "why_it_happens", "reteach_tip", "practice_questions"],
                },
            },
        },
        "required": ["summary", "groups"],
    },
}

# ---------- A sample class, so you can test without photos ----------
SAMPLE_QUESTION = "Solve 3x - 5 = 10"
SAMPLE_SCRIPTS = [
    {"name": "Ade", "working": "3x = 10 - 5\n3x = 5\nx = 5/3"},
    {"name": "Bisi", "working": "3x = 10 + 5\n3x = 15\nx = 5"},
    {"name": "Chidi", "working": "3x = 10 - 5\n3x = 5\nx = 1.67"},
    {"name": "Dayo", "working": "3x = 10 + 5\n3x = 15\nx = 15 - 3\nx = 12"},
    {"name": "Emeka", "working": "3x = 15\nx = 5"},
    {"name": "Fatima", "working": "-5 = 10 - 3x\n3x = 15\nx = 5"},
    {"name": "Gift", "working": "3x = 10 + 5\n3x = 15\nx = 3 x 15\nx = 45"},
    {"name": "Hassan", "working": "x - 5 = 10/3\nx = 3.33 + 5\nx = 8.33"},
]


# ---------- Helper functions ----------
def shrink_photo(uploaded_file):
    """Make a phone photo smaller so it uploads fast and uses less data."""
    img = ImageOps.exif_transpose(Image.open(uploaded_file)).convert("RGB")
    img.thumbnail((1568, 1568))
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=85)
    return base64.standard_b64encode(buffer.getvalue()).decode("utf-8")


def ask_claude(instructions, content, tool, max_tokens):
    """Ask Claude and get its answer back as a filled-in form (a Python dict). Tries twice."""
    last_error = None
    for _ in range(2):
        try:
            response = client.messages.create(
                model=MODEL,
                max_tokens=max_tokens,
                system=instructions + f"\n\nAlways give your answer by calling the {tool['name']} tool.",
                tools=[tool],
                messages=[{"role": "user", "content": content}],
            )
            for block in response.content:
                if block.type == "tool_use":
                    return block.input
            # Backup: if Claude answered in plain text, look for a JSON object in it
            text = "".join(block.text for block in response.content if block.type == "text")
            start, end = text.find("{"), text.rfind("}")
            if start != -1 and end > start:
                return json.loads(text[start:end + 1])
            last_error = "Claude did not return a result."
        except Exception as error:
            last_error = str(error)
    raise RuntimeError(last_error)




def check_script(question, script, errors):
    """Check ONE student's script and return what Claude found."""
    content = []
    if "photo" in script:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": script["photo"]},
        })
        content.append({"type": "text", "text": f"Question: {question}\n\nThe student's working is in the photo."})
    else:
        content.append({"type": "text", "text": f"Question: {question}\n\nThe student's working:\n{script['working']}"})

    try:
        result = dict(ask_claude(CHECK_INSTRUCTIONS, content, CHECK_TOOL, max_tokens=2000))
    except Exception as error:
        errors.append(f"{script['name']}: {error}")
        result = {"readable": False, "final_answer_correct": False, "first_wrong_step": "",
                  "mistake": "", "explanation": "Could not be checked automatically. Please review it manually."}
    read_name = str(result.get("student_name") or "").strip()
    result["name"] = read_name if "photo" in script and read_name else script["name"]
    return result


def read_question(photo_b64):
    """Read the test question from a photo of the question paper."""
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": photo_b64}},
        {"type": "text", "text": "Copy out the maths question in this photo."},
    ]
    result = ask_claude("You read maths questions from photos for a teacher. Copy the question exactly, in plain text.",
                        content, READ_QUESTION_TOOL, max_tokens=1000)
    return str(result.get("question", "")).strip()


def unique_names(results):
    """If two scripts have the same name, add (2), (3)... so every student is separate."""
    seen = {}
    for r in results:
        seen[r["name"]] = seen.get(r["name"], 0) + 1
        if seen[r["name"]] > 1:
            r["name"] = f'{r["name"]} ({seen[r["name"]]})'


def simple_groups(needs_help):
    """Backup plan: group students whose mistakes have the same name."""
    found = {}
    for r in needs_help:
        found.setdefault(r.get("mistake") or "Other error", []).append(r["name"])
    ordered = sorted(found.items(), key=lambda item: -len(item[1]))
    return {
        "summary": f"{len(needs_help)} student(s) need support. Grouped by error name.",
        "groups": [{"misconception": name, "students": students, "why_it_happens": "",
                    "reteach_tip": "", "practice_questions": []} for name, students in ordered],
    }


def compute_class(question, scripts, on_progress=None):
    """Check every script, then group the mistakes for the whole class. Returns the report."""
    errors, results = [], []
    for i, script in enumerate(scripts):
        results.append(check_script(question, script, errors))
        if on_progress:
            on_progress(i + 1, len(scripts))
    unique_names(results)

    needs_help = [r for r in results if r.get("readable") and (not r.get("final_answer_correct") or r.get("mistake"))]
    groups = {"summary": "All readable scripts were correct.", "groups": []}
    if needs_help:
        lines = "\n".join(f"- {r['name']}: {r['mistake']} ({r['explanation']})" for r in needs_help)
        try:
            groups = ask_claude(
                GROUP_INSTRUCTIONS,
                [{"type": "text", "text": f"Question: {question}\n\nStudents and their mistakes:\n{lines}"}],
                GROUP_TOOL,
                max_tokens=6000,
            )
        except Exception as error:
            errors.append(f"Class analysis: {error}")
            groups = simple_groups(needs_help)
    return {"question": question, "results": results, "groups": groups, "errors": errors}


def mark_class(question, scripts):
    """compute_class with a progress bar on screen."""
    bar = st.progress(0.0, text="Marking scripts")
    report = compute_class(question, scripts,
                           lambda done, total: bar.progress(done / total, text=f"Marked {done} of {total} scripts"))
    bar.empty()
    return report


@st.cache_data(ttl=24 * 3600, show_spinner="Marking the sample class")
def sample_report():
    """The sample class is marked live by Claude, then reused for a day so it is instant and cheap."""
    report = compute_class(SAMPLE_QUESTION, SAMPLE_SCRIPTS)
    report["sample"] = True
    return report


# ---------- Plans ----------
FREE_LIMIT = 15        # scripts a month on the free plan
PAID_LIMIT = 150       # scripts a month on the monthly plan
PRICE_NAIRA = 2500     # monthly plan price
LAGOS = timezone(timedelta(hours=1))


def lagos_now():
    return datetime.now(LAGOS)


def month_key():
    return lagos_now().strftime("%Y-%m")


# Guards that protect the Claude credits from abuse (easy to change here)
FREE_DAILY_CAP = 50           # free-plan scripts per day, across ALL free accounts together
SIGNUPS_PER_DAY = 50          # new accounts per day, across the whole app
QUESTION_READS_PER_DAY = 20   # question photos read per account per day
MAX_PER_RUN = 60              # script photos in one marking run


def day_key():
    return lagos_now().strftime("%Y-%m-%d")


def counter(name):
    try:
        return store.counter_value(db, day_key(), name)
    except Exception:
        return 0


def count(name, amount=1):
    try:
        store.add_to_counter(db, day_key(), name, amount)
    except Exception:
        pass   # a counter problem should never stop a teacher's work


def plan_info(teacher):
    paid = teacher.get("plan") == "monthly" and str(teacher.get("plan_until") or "") > datetime.now(timezone.utc).isoformat()
    used = store.scripts_used(db, teacher["id"], month_key())
    limit = PAID_LIMIT if paid else FREE_LIMIT
    return {"paid": paid, "used": used, "limit": limit, "left": max(0, limit - used),
            "name": "Monthly plan" if paid else "Free plan"}


PRICE_KOBO = PRICE_NAIRA * 100   # Paystack counts in kobo


def nice_day(iso):
    try:
        return datetime.fromisoformat(str(iso)).astimezone(LAGOS).strftime("%-d %B %Y")
    except Exception:
        return str(iso)[:10]


def confirm_payment(reference):
    """Ask Paystack about a payment and switch on the monthly plan if it was paid.
    Returns (kind, message) where kind is success, info or warning."""
    record = store.get_payment(db, reference)
    if record is None:
        return ("warning", "We couldn't find that payment in ClassCheck. If money left your account, "
                           f"contact us with this reference: {reference}")
    if record["status"] == "paid":
        teacher_now = store.get_teacher(db, record["teacher_id"]) or {}
        return ("success", f"This payment is already confirmed. Your monthly plan runs until "
                           f"{nice_day(teacher_now.get('plan_until'))}.")
    try:
        result = payments.check_payment(PAYSTACK_KEY, reference)
    except payments.PaymentError as error:
        return ("warning", f"We couldn't check the payment with Paystack: {error}")
    if not result["paid"]:
        return ("info", "Paystack hasn't confirmed this payment yet. If you've just paid, wait a minute "
                        "and tap \"I've paid, check my payment\" in the My account tab.")
    if result["currency"] != "NGN" or result["amount"] < record["amount"]:
        return ("warning", "The amount paid doesn't match the plan price, so the plan wasn't switched on. "
                           f"Contact us with this reference: {reference}")
    until = store.complete_payment(db, reference)
    if until is None:   # another tab confirmed it a moment ago
        teacher_now = store.get_teacher(db, record["teacher_id"]) or {}
        until = teacher_now.get("plan_until")
    return ("success", f"Payment confirmed. Thank you! Your monthly plan is active until {nice_day(until)}.")


def show_payment_note():
    note = st.session_state.pop("payment_note", None)
    if note:
        kind, message = note
        {"success": st.success, "info": st.info}.get(kind, st.warning)(message)


def greeting(name):
    hour = lagos_now().hour
    part = "Good morning" if hour < 12 else ("Good afternoon" if hour < 17 else "Good evening")
    return f"{part}, {name.split()[0]}"


def log_out():
    for key in list(st.session_state.keys()):
        del st.session_state[key]


# ---------- Shared screens ----------
ACCOUNT_STYLE = """
<style>
.cc-hero {font-size: 2rem; line-height: 1.15; font-weight: 700; color: #0B1F4D; letter-spacing: -0.02em; margin: 0.4rem 0 0.8rem 0;}
.cc-lead {font-size: 1.05rem; color: #334155; max-width: 34rem; margin-bottom: 1rem;}
.cc-steps {margin: 0 0 1.2rem 0; padding-left: 1.2rem; color: #0F172A;}
.cc-steps li {margin-bottom: 0.35rem;}
.cc-hello {font-size: 1.5rem; font-weight: 700; color: #0B1F4D; margin: 0;}
.cc-plan {display: inline-block; background: #E0E8FB; color: #1D4ED8; border-radius: 999px; padding: 0.25rem 0.8rem; font-size: 0.88rem; font-weight: 600;}
.cc-meter {background: #EEF2F8; border-radius: 6px; height: 0.8rem; overflow: hidden; margin: 0.4rem 0 0.3rem 0;}
.cc-meter div {background: #1D4ED8; height: 100%;}
.cc-price {font-size: 1.6rem; font-weight: 700; color: #0B1F4D;}
.cc-sample-banner {background: #FFF7E6; border: 1px solid #F5D9A8; border-radius: 8px; padding: 0.7rem 1rem; color: #5B4512; margin: 1rem 0;}
</style>
"""
st.markdown(ACCOUNT_STYLE, unsafe_allow_html=True)


def show_report(report):
    results, groups = report["results"], report["groups"]
    unreadable = [r for r in results if not r.get("readable")]
    correct = [r for r in results if r.get("readable") and r.get("final_answer_correct") and not r.get("mistake")]

    st.markdown('<div class="cc-header" style="margin-top:2rem"><div class="cc-brand" style="font-size:1.5rem">'
                'Class report</div><div class="cc-tagline">Question: '
                + html.escape(report["question"]) + '</div></div>', unsafe_allow_html=True)
    st.markdown(f'<div class="cc-summary">{html.escape(groups.get("summary", ""))}</div>', unsafe_allow_html=True)
    if report.get("saved_to"):
        st.success(f"Saved to {report['saved_to']}. Open the Class progress tab to see how the class is doing over time.")
    elif report.get("save_error"):
        st.error(f"This report could not be saved: {report['save_error']}")
    elif report.get("sample"):
        st.caption("Sample results are not saved and don't count towards your monthly scripts.")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Scripts marked", len(results))
    m2.metric("Correct", len(correct))
    m3.metric("Need support", len(results) - len(correct) - len(unreadable))
    m4.metric("Teacher review", len(unreadable))

    if groups.get("groups"):
        st.markdown('<div class="cc-section">Most common errors</div>', unsafe_allow_html=True)
        most = max(len(g["students"]) for g in groups["groups"])
        bars = "".join(
            f'<div class="cc-bar-row"><div class="cc-bar-label">{html.escape(g["misconception"])}</div>'
            f'<div class="cc-bar-track"><div class="cc-bar" style="width:{len(g["students"]) / most * 100:.0f}%"></div></div>'
            f'<div class="cc-bar-count">{len(g["students"])}</div></div>'
            for g in groups["groups"]
        )
        st.markdown(f'<div class="cc-bars">{bars}</div>', unsafe_allow_html=True)
        st.caption("Number of students with each error")

        st.markdown('<div class="cc-section">Re-teaching plan</div>', unsafe_allow_html=True)
        for g in groups["groups"]:
            with st.container(border=True):
                st.markdown(
                    f'<div class="cc-card-title">{html.escape(g["misconception"])}'
                    f'<span class="cc-badge">{len(g["students"])} student(s)</span></div>',
                    unsafe_allow_html=True,
                )
                st.markdown('<div class="cc-label">Students</div>', unsafe_allow_html=True)
                st.write(", ".join(g["students"]))
                if g.get("why_it_happens"):
                    st.markdown('<div class="cc-label">Why it happens</div>', unsafe_allow_html=True)
                    st.write(g["why_it_happens"])
                if g.get("reteach_tip"):
                    st.markdown('<div class="cc-label">How to re-teach it</div>', unsafe_allow_html=True)
                    st.write(g["reteach_tip"])
                if g.get("practice_questions"):
                    st.markdown('<div class="cc-label">Practice questions</div>', unsafe_allow_html=True)
                    for n, q in enumerate(g["practice_questions"], start=1):
                        st.write(f"{n}. {q}")

    if unreadable:
        st.warning("Please review these scripts manually (could not be read or checked): "
                   + ", ".join(r["name"] for r in unreadable))

    st.markdown('<div class="cc-section">Individual results</div>', unsafe_allow_html=True)
    table = pd.DataFrame([{
        "Student": r["name"],
        "Result": "Teacher review" if not r.get("readable")
        else ("Correct" if r.get("final_answer_correct") and not r.get("mistake") else "Needs support"),
        "Error": r.get("mistake", ""),
        "Where it went wrong": r.get("first_wrong_step", ""),
        "Note": r.get("explanation", ""),
    } for r in results]).set_index("Student")
    st.table(table)  # st.table wraps long text, so every note shows in full

    if report.get("errors"):
        with st.expander("Technical details (for troubleshooting)"):
            for line in report["errors"]:
                st.code(line)


def show_progress(history, key):
    """The progress view for a list of saved tests."""
    summary = progress.summarize(history)
    st.markdown(f'<div class="cc-headline">{html.escape(progress.headline(summary))}</div>', unsafe_allow_html=True)
    p1, p2, p3 = st.columns(3)
    p1.metric("Tests saved", len(summary["tests"]))
    p2.metric("Latest test correct", f'{summary["tests"][-1]["pct"]}%')
    p3.metric("Students tracked", len(summary["students"]))

    st.markdown('<div class="cc-section">Correct answers per test</div>', unsafe_allow_html=True)
    st.markdown(progress.tests_html(summary), unsafe_allow_html=True)

    st.markdown('<div class="cc-section">Needs attention</div>', unsafe_allow_html=True)
    st.markdown(progress.attention_html(summary), unsafe_allow_html=True)

    st.markdown('<div class="cc-section">Most common errors across all tests</div>', unsafe_allow_html=True)
    st.markdown(progress.errors_html(summary), unsafe_allow_html=True)
    st.caption("Number of times each error was made")

    st.markdown('<div class="cc-section">Student history</div>', unsafe_allow_html=True)
    student = st.selectbox("Choose a student", summary["students"], key=f"student_{key}")
    if student:
        st.table(pd.DataFrame(progress.student_rows(history, student)).set_index("Date"))


def footer():
    st.markdown(
        '<div class="cc-footer">ClassCheck uses Claude to read and check working. '
        'Results are suggestions: the teacher reviews them before sharing with students.</div>',
        unsafe_allow_html=True,
    )


# ---------- Coming back from Paystack ----------
returned_reference = str(st.query_params.get("reference") or st.query_params.get("trxref") or "")
if returned_reference:
    st.query_params.clear()
    # Only accept references that look like ours; ignore anything else typed into the link
    if db is not None and PAYSTACK_KEY and re.fullmatch(r"cc-\d+-[0-9a-f]{16}", returned_reference):
        with st.spinner("Checking your payment with Paystack"):
            try:
                st.session_state.payment_note = confirm_payment(str(returned_reference))
            except Exception as error:
                st.session_state.payment_note = ("warning", f"We couldn't check the payment: {error}")
        st.session_state.came_from_paystack = True

# ---------- Welcome screen (not logged in) ----------
teacher = st.session_state.get("teacher") if db is not None else None

if teacher is None:
    if st.session_state.get("came_from_paystack"):
        show_payment_note()
        st.caption("For your safety, log in again to keep using ClassCheck. "
                   "If your ClassCheck tab is still open, you can close this one.")
    left, right = st.columns([1.1, 1], gap="large")
    with left:
        st.markdown('<div class="cc-hero">See what your whole class got wrong, in minutes.</div>'
                    '<div class="cc-lead">Snap your students\' maths scripts. ClassCheck checks every step, '
                    'groups the class\'s mistakes, tells you what to re-teach and tracks progress over time.</div>'
                    '<ol class="cc-steps"><li>Create a free account and add your class</li>'
                    '<li>Snap or upload one photo per student</li>'
                    '<li>Get the class report and re-teaching plan</li></ol>', unsafe_allow_html=True)
        st.caption(f"Free plan: {FREE_LIMIT} scripts a month. Monthly plan: ₦{PRICE_NAIRA:,} for up to {PAID_LIMIT} scripts.")
        if st.button("Try the sample class, no account needed"):
            st.session_state.sample_mode = True

    with right:
        if db is None:
            st.warning("Accounts are unavailable right now because the database could not be reached. "
                       "You can still try the sample class.")
            if db_problem:
                with st.expander("Technical details (for troubleshooting)"):
                    st.code(db_problem[:1500])
        else:
            with st.container(border=True):
                sign_up_tab, log_in_tab = st.tabs(["Create account", "Log in"])
                with sign_up_tab:
                    with st.form("sign_up_form"):
                        full_name = st.text_input("Full name", placeholder="e.g. Tosin Adeyemi")
                        email = st.text_input("Email address", placeholder="you@example.com")
                        school = st.text_input("School (optional)")
                        password = st.text_input("Password", type="password", placeholder="At least 8 characters")
                        signed_up = st.form_submit_button("Create account", type="primary", use_container_width=True)
                    if signed_up:
                        try:
                            if counter("signups") >= SIGNUPS_PER_DAY:
                                raise store.AccountError("ClassCheck has reached today's limit for new accounts. "
                                                         "Please try again tomorrow.")
                            st.session_state.teacher = store.create_teacher(db, full_name, email, password, school)
                            st.session_state.new_account = True
                            count("signups")
                        except store.AccountError as error:
                            st.warning(str(error))
                        except Exception as error:
                            st.error(f"Could not create the account: {error}")
                        if st.session_state.get("teacher"):
                            st.rerun()
                with log_in_tab:
                    with st.form("log_in_form"):
                        email = st.text_input("Email address", key="login_email")
                        password = st.text_input("Password", type="password", key="login_password")
                        logged_in = st.form_submit_button("Log in", type="primary", use_container_width=True)
                    if logged_in:
                        try:
                            st.session_state.teacher = store.log_in(db, email, password)
                        except store.AccountError as error:
                            st.warning(str(error))
                        except Exception as error:
                            st.error(f"Could not log in: {error}")
                        if st.session_state.get("teacher"):
                            st.rerun()
                    st.caption("Forgot your password? Contact us and we'll reset it for you.")

    if st.session_state.get("sample_mode"):
        st.markdown('<div class="cc-sample-banner">You\'re viewing a sample class. Create a free account '
                    'to mark your own students\' scripts and save their progress.</div>', unsafe_allow_html=True)
        sample_tab, sample_progress_tab = st.tabs(["Sample class report", "Sample class progress"])
        with sample_tab:
            try:
                show_report(sample_report())
            except Exception as error:
                st.error(f"The sample class could not be marked right now: {error}")
        with sample_progress_tab:
            st.caption("Sample data: a made-up class of 8 students over 4 weekly tests.")
            show_progress(progress.SAMPLE_HISTORY, "welcome_sample")
    footer()
    st.stop()


# ---------- Logged in ----------
teacher = store.get_teacher(db, teacher["id"]) or teacher   # refresh plan details
st.session_state.teacher = teacher
plan = plan_info(teacher)

top_left, top_right = st.columns([3, 1], vertical_alignment="center")
with top_left:
    st.markdown(f'<p class="cc-hello">{html.escape(greeting(teacher["full_name"]))}</p>'
                f'<span class="cc-plan">{plan["name"]}: {plan["used"]} of {plan["limit"]} scripts used this month</span>',
                unsafe_allow_html=True)
with top_right:
    if st.button("Log out", use_container_width=True):
        log_out()
        st.rerun()

st.session_state.pop("came_from_paystack", None)
show_payment_note()

if st.session_state.pop("new_account", False):
    st.success(f"Welcome to ClassCheck! Your free plan includes {FREE_LIMIT} scripts a month. Start by adding your first class.")

# ---------- Classes ----------
classes = store.teacher_classes(db, teacher["id"])
if not classes:
    with st.container(border=True):
        st.markdown('<div class="cc-card-title">Add your first class</div>', unsafe_allow_html=True)
        st.caption("Reports are saved to a class so you can track its progress. You can add more classes later.")
        with st.form("first_class_form"):
            c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
            first_class = c1.text_input("Class name", placeholder="e.g. SS2 Gold")
            added = c2.form_submit_button("Add class", type="primary", use_container_width=True)
        if added:
            made = None
            try:
                made = store.create_teacher_class(db, teacher["id"], first_class)
            except store.AccountError as error:
                st.warning(str(error))
            if made:
                st.session_state.next_class_id = made["id"]
                st.rerun()
    footer()
    st.stop()

class_names = {c["id"]: c["name"] for c in classes}
if "next_class_id" in st.session_state:          # a class was just added: select it
    st.session_state.class_id = st.session_state.pop("next_class_id")
if st.session_state.get("class_id") not in class_names:
    st.session_state.class_id = classes[0]["id"]
pick, add = st.columns([3, 1], vertical_alignment="bottom")
with pick:
    st.selectbox("Class", list(class_names), format_func=lambda cid: class_names[cid], key="class_id")
with add:
    with st.popover("Add a class", use_container_width=True):
        with st.form("add_class_form", clear_on_submit=True):
            new_class = st.text_input("Class name", placeholder="e.g. JSS3 Blue")
            added = st.form_submit_button("Add class", type="primary")
        if added:
            made = None
            try:
                made = store.create_teacher_class(db, teacher["id"], new_class)
            except store.AccountError as error:
                st.warning(str(error))
            if made:
                st.session_state.next_class_id = made["id"]
                st.rerun()
class_id = st.session_state.class_id
class_name = class_names[class_id]

tab_mark, tab_progress, tab_account = st.tabs(["Mark scripts", "Class progress", "My account"])

# ---------- Mark scripts ----------
with tab_mark:
    with st.expander("How to use ClassCheck", expanded=False):
        st.markdown(f"""
1. **Choose the class** at the top. Each report is saved to that class.
2. **Add the test question.** Type it, or snap a photo of the question paper. Check the question before marking.
3. **Add the students' scripts.** One photo per student. On a phone, tap **Upload** and choose **Camera**, or pick photos from your gallery.
4. **Make sure each student's name is written clearly at the top of their script.** ClassCheck reads it automatically.
5. **Tap Mark scripts.** ClassCheck checks every script step by step, then shows the class report and saves it.

Each script marked counts towards your monthly scripts ({plan["used"]} of {plan["limit"]} used this month).
**Tips for good photos:** good light, the whole page in the frame, one script per photo, no shadows.
""")

    section(1, "Test question")
    question_mode = st.radio("How would you like to add the question?", ["Type it", "Snap or upload a photo"],
                             horizontal=True)
    if question_mode == "Type it":
        question = st.text_input("Type the question the class answered", placeholder="e.g. Solve 3x - 5 = 10")
    else:
        question_photo = st.file_uploader("Photo of the question", type=["jpg", "jpeg", "png", "webp"],
                                          key="question_photo")
        if question_photo is not None:
            photo_id = f"{question_photo.name}-{question_photo.size}"
            if st.session_state.get("question_photo_id") != photo_id:
                reads_name = f"question_reads:{teacher['id']}"
                if counter(reads_name) >= QUESTION_READS_PER_DAY:
                    st.session_state.read_question = ""
                    st.warning(f"You've used today's {QUESTION_READS_PER_DAY} question photo reads. "
                               "Please type the question below. Photo reading is available again tomorrow.")
                else:
                    count(reads_name)
                    with st.spinner("Reading the question"):
                        try:
                            st.session_state.read_question = read_question(shrink_photo(question_photo))
                        except Exception:
                            st.session_state.read_question = ""
                            st.warning("The question could not be read. Please type it below.")
                st.session_state.question_photo_id = photo_id
        question = st.text_input("Check the question (correct it if anything is wrong)",
                                 value=st.session_state.get("read_question", "") if question_photo else "",
                                 placeholder="The question will appear here after you add the photo")

    section(2, "Student scripts")
    photos = st.file_uploader("Upload or snap one photo per student", type=["jpg", "jpeg", "png", "webp"],
                              accept_multiple_files=True)
    st.caption("Each student's name should be written clearly at the top of their script. "
               "ClassCheck reads it automatically. If no name is found, the photo's file name is used.")

    section(3, "Run the analysis")
    st.caption(f"Marking for {class_name}. {plan['left']} of {plan['limit']} scripts left this month.")
    col1, col2, _ = st.columns([1, 1, 2])
    if col1.button("Mark scripts", type="primary", use_container_width=True):
        if not question:
            st.warning("Enter the test question first.")
        elif not photos:
            st.warning("Upload at least one script photo.")
        elif len(photos) > MAX_PER_RUN:
            st.warning(f"You can mark up to {MAX_PER_RUN} scripts at a time, but uploaded {len(photos)}. "
                       "Split the class into smaller batches. Each batch is saved to the same class.")
        elif len(photos) > plan["left"]:
            if plan["left"] == 0 and plan["paid"]:
                st.warning(f"You've used all {plan['limit']} scripts on your monthly plan this month. "
                           "Your scripts reset on the 1st of next month.")
            elif plan["left"] == 0:
                st.warning(f"You've used all {plan['limit']} free scripts this month. "
                           "Upgrade in the My account tab to keep marking.")
            else:
                st.warning(f"You have {plan['left']} script(s) left this month, but uploaded {len(photos)}. "
                           f"Remove some photos and mark {plan['left']} now"
                           + ("." if plan["paid"] else ", or upgrade in the My account tab."))
        elif not plan["paid"] and counter("free_scripts") + len(photos) > FREE_DAILY_CAP:
            room = max(0, FREE_DAILY_CAP - counter("free_scripts"))
            if room == 0:
                st.warning("ClassCheck has reached today's limit for free marking. Please try again tomorrow, "
                           "or upgrade in the My account tab to mark straight away.")
            else:
                st.warning(f"Only {room} more free script(s) can be marked on ClassCheck today. "
                           f"Remove some photos and mark {room} now, try again tomorrow, "
                           "or upgrade in the My account tab.")
        else:
            scripts = [{"name": p.name.rsplit(".", 1)[0], "photo": shrink_photo(p)} for p in photos]
            report = mark_class(question, scripts)
            if not plan["paid"]:
                count("free_scripts", len(scripts))
            try:
                store.add_usage(db, teacher["id"], month_key(), len(scripts))
                store.save_report(db, class_id, report)
                report["saved_to"] = class_name
            except Exception as error:
                report["save_error"] = str(error)
            st.session_state.report = report
            st.rerun()

    if col2.button("Load sample class", use_container_width=True):
        try:
            st.session_state.report = sample_report()
        except Exception as error:
            st.error(f"The sample class could not be marked right now: {error}")

    if st.session_state.get("report"):
        show_report(st.session_state.report)

# ---------- Class progress ----------
with tab_progress:
    try:
        history = store.load_history(db, class_id)
    except Exception as error:
        history = None
        st.error(f"Could not load saved reports: {error}")
    if history == []:
        st.info(f"No saved tests for {class_name} yet. Mark scripts in the Mark scripts tab "
                "and each report is saved here automatically.")
    elif history:
        show_progress(history, f"class_{class_id}")
        with st.expander("Remove a saved test"):
            options = {f'{progress.nice_date(t["date"])}: {t["question"]}': t["id"] for t in history}
            choice = st.selectbox("Test to remove", list(options))
            if st.button("Remove this test"):
                removed = False
                try:
                    store.delete_test(db, class_id, options[choice])
                    removed = True
                except Exception as error:
                    st.error(f"Could not remove the test: {error}")
                if removed:
                    st.rerun()

    if st.toggle("Show a sample class's progress", key="show_sample_progress"):
        st.caption("Sample data: a made-up class of 8 students over 4 weekly tests.")
        show_progress(progress.SAMPLE_HISTORY, "sample")

# ---------- My account ----------
with tab_account:
    plan_col, profile_col = st.columns(2, gap="large")
    with plan_col:
        st.markdown('<div class="cc-section">Your plan</div>', unsafe_allow_html=True)
        with st.container(border=True):
            pct = min(100, round(100 * plan["used"] / plan["limit"])) if plan["limit"] else 0
            st.markdown(f'<div class="cc-card-title">{plan["name"]}</div>'
                        f'<div class="cc-meter"><div style="width:{pct}%"></div></div>'
                        f'<div class="cc-muted">{plan["used"]} of {plan["limit"]} scripts used this month. '
                        f'Resets on the 1st of each month.</div>', unsafe_allow_html=True)
            if plan["paid"]:
                st.caption(f"Paid until {nice_day(teacher.get('plan_until'))}. "
                           "When it ends you move back to the free plan, and you can pay again any time.")
        if not plan["paid"]:
            with st.container(border=True):
                st.markdown(f'<div class="cc-card-title">Monthly plan</div>'
                            f'<div class="cc-price">₦{PRICE_NAIRA:,} <span class="cc-muted" style="font-size:1rem;'
                            f'font-weight:400">for 30 days</span></div>'
                            f'<div class="cc-muted">Up to {PAID_LIMIT} scripts a month, saved reports and class '
                            f'progress for all your classes. One payment, no automatic renewal.</div>',
                            unsafe_allow_html=True)
                if not PAYSTACK_KEY:
                    st.button("Upgrade (online payment coming soon)", disabled=True, use_container_width=True)
                else:
                    if payments.is_test_key(PAYSTACK_KEY):
                        st.caption("Test mode: no real money is taken. On Paystack, pay with the test card "
                                   "4084 0840 8408 4081, CVV 408, any future expiry date.")
                    if st.button(f"Upgrade for ₦{PRICE_NAIRA:,}", type="primary", use_container_width=True):
                        reference = payments.new_reference(teacher["id"])
                        try:
                            store.new_payment(db, teacher["id"], reference, PRICE_KOBO)
                            st.session_state.pay_link = payments.start_payment(
                                PAYSTACK_KEY, teacher["email"], PRICE_KOBO, reference, APP_URL, teacher["id"])
                        except Exception as error:
                            try:
                                store.cancel_payment(db, reference)
                            except Exception:
                                pass
                            st.warning(f"Couldn't start the payment: {error}")
                    if st.session_state.get("pay_link"):
                        st.link_button(f"Pay ₦{PRICE_NAIRA:,} on Paystack", st.session_state.pay_link,
                                       type="primary", use_container_width=True)
                        st.caption("Paystack opens in a new tab. Pay by card, bank transfer or USSD. "
                                   "When you're done, come back to this tab and tap the button below.")
                    pending = store.pending_payments(db, teacher["id"])
                    if pending and st.button("I've paid, check my payment", use_container_width=True):
                        note = None
                        with st.spinner("Checking your payment with Paystack"):
                            try:
                                for payment in pending:          # newest first; stop at the one that was paid
                                    note = confirm_payment(payment["reference"])
                                    if note[0] == "success":
                                        break
                            except Exception as error:
                                note = ("warning", f"We couldn't check the payment: {error}")
                        st.session_state.payment_note = note
                        if note and note[0] == "success":
                            st.session_state.pop("pay_link", None)
                        st.rerun()
    with profile_col:
        st.markdown('<div class="cc-section">Your details</div>', unsafe_allow_html=True)
        with st.form("profile_form"):
            new_name = st.text_input("Full name", value=teacher["full_name"])
            new_school = st.text_input("School", value=teacher.get("school") or "")
            st.text_input("Email address", value=teacher["email"], disabled=True)
            saved = st.form_submit_button("Save changes")
        if saved:
            ok = False
            try:
                store.update_profile(db, teacher["id"], new_name, new_school)
                ok = True
            except store.AccountError as error:
                st.warning(str(error))
            if ok:
                st.rerun()
        st.caption(f"Your classes: {', '.join(class_names.values())}")

footer()
