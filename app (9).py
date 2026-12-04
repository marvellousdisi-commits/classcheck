import base64
import html
import io
import json

import anthropic
import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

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


def check_script(question, script):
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
        st.session_state.setdefault("errors", []).append(f"{script['name']}: {error}")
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


def mark_class(question, scripts):
    """Check every script, then group the mistakes for the whole class."""
    st.session_state.errors = []
    results = []
    progress = st.progress(0.0, text="Marking scripts")
    for i, script in enumerate(scripts):
        results.append(check_script(question, script))
        progress.progress((i + 1) / len(scripts), text=f"Marked {i + 1} of {len(scripts)} scripts")
    progress.empty()
    unique_names(results)

    needs_help = [r for r in results if r.get("readable") and (not r.get("final_answer_correct") or r.get("mistake"))]
    groups = {"summary": "All readable scripts were correct.", "groups": []}
    if needs_help:
        lines = "\n".join(f"- {r['name']}: {r['mistake']} ({r['explanation']})" for r in needs_help)
        with st.spinner("Analysing patterns across the class"):
            try:
                groups = ask_claude(
                    GROUP_INSTRUCTIONS,
                    [{"type": "text", "text": f"Question: {question}\n\nStudents and their mistakes:\n{lines}"}],
                    GROUP_TOOL,
                    max_tokens=6000,
                )
            except Exception as error:
                st.session_state.errors.append(f"Class analysis: {error}")
                groups = simple_groups(needs_help)

    st.session_state.report = {"question": question, "results": results, "groups": groups}


# ---------- Your class (saved reports and progress) ----------
def open_class(cls):
    st.session_state.class_id = cls["id"]
    st.session_state.class_name = cls["name"]
    st.session_state.pop("pending_class", None)


if db is None:
    if db_problem:
        st.warning("Saving is unavailable right now: the database could not be reached. Marking still works.")
        with st.expander("Technical details (for troubleshooting)"):
            st.code(db_problem[:1500])
    else:
        st.caption("Saving is off. Add DATABASE_URL to the app's Secrets to save reports and track progress.")
elif st.session_state.get("class_id"):
    bar, switch = st.columns([5, 1])
    bar.markdown(f'<div class="cc-classbar">Class: <b>{html.escape(st.session_state.class_name)}</b>'
                 '<span class="cc-muted">Every report you mark is saved here automatically.</span></div>',
                 unsafe_allow_html=True)
    if switch.button("Switch class", use_container_width=True):
        for key in ("class_id", "class_name", "pending_class"):
            st.session_state.pop(key, None)
        st.rerun()
else:
    with st.container(border=True):
        st.markdown('<div class="cc-card-title">Open your class to save reports and track progress</div>',
                    unsafe_allow_html=True)
        st.caption("Use a class name and a PIN of 4 to 8 digits. Use the same name and PIN next time to see "
                   "your saved reports. You can also mark scripts without opening a class.")
        with st.form("open_class_form"):
            c1, c2, c3 = st.columns([2, 1, 1], vertical_alignment="bottom")
            class_name = c1.text_input("Class name", placeholder="e.g. SS2 Gold")
            class_pin = c2.text_input("PIN", type="password", max_chars=8, placeholder="4 to 8 digits")
            submitted = c3.form_submit_button("Open class", type="primary", use_container_width=True)
        if submitted:
            if not store.clean_name(class_name):
                st.warning("Enter a class name.")
            elif not store.valid_pin(class_pin):
                st.warning("The PIN must be 4 to 8 digits.")
            else:
                opened = False
                try:
                    found = store.find_class(db, class_name, class_pin)
                    if found:
                        open_class(found)
                        opened = True
                    elif store.name_taken(db, class_name):
                        st.session_state.pending_class = (class_name, class_pin)
                    else:
                        open_class(store.create_class(db, class_name, class_pin))
                        opened = True
                except Exception as error:
                    st.error(f"Could not open the class: {error}")
                if opened:
                    st.rerun()
        pending = st.session_state.get("pending_class")
        if pending:
            st.warning(f"No class called {store.clean_name(pending[0])} uses that PIN. If you mistyped the PIN, "
                       "try again. Or create a new class with this name and PIN.")
            if st.button(f"Create new class: {store.clean_name(pending[0])}"):
                created = False
                try:
                    open_class(store.create_class(db, *pending))
                    created = True
                except Exception as error:
                    st.error(f"Could not create the class: {error}")
                if created:
                    st.rerun()

tab_mark, tab_progress = st.tabs(["Mark scripts", "Class progress"])

with tab_mark:
    # ---------- How to use (guide for teachers) ----------
    with st.expander("How to use ClassCheck", expanded=False):
        st.markdown("""
    1. **Add the test question.** Type it, or snap a photo of the question paper. Check the question before marking.
    2. **Add the students' scripts.** One photo per student. On a phone, tap **Upload** and choose **Camera** to snap each script.
    3. **Make sure each student's name is written clearly at the top of their script.** ClassCheck reads the name automatically, so you don't need to rename photos.
    4. **Tap Mark scripts.** ClassCheck checks every script step by step, then shows the class report.
    5. **Review the report.** It shows the most common errors, which students made them, how to re-teach each one, and practice questions. Scripts that could not be read are marked **Teacher review**.

    **Tips for good photos:** good light, the whole page in the frame, one script per photo, no shadows.
    Want to see an example first? Tap **Load sample class**.
    """)

    # ---------- What the teacher fills in ----------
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
    photos = st.file_uploader(
        "Upload or snap one photo per student",
        type=["jpg", "jpeg", "png", "webp"],
        accept_multiple_files=True,
    )
    st.caption("Each student's name should be written clearly at the top of their script. "
               "ClassCheck reads it automatically. If no name is found, the photo's file name is used.")

    section(3, "Run the analysis")
    col1, col2, _ = st.columns([1, 1, 2])
    if col1.button("Mark scripts", type="primary", use_container_width=True):
        if not question:
            st.warning("Enter the test question first.")
        elif not photos:
            st.warning("Upload at least one script photo.")
        else:
            scripts = [{"name": p.name.rsplit(".", 1)[0], "photo": shrink_photo(p)} for p in photos]
            mark_class(question, scripts)
            if db is not None and st.session_state.get("class_id"):
                try:
                    store.save_report(db, st.session_state.class_id, st.session_state.report)
                    st.session_state.report["saved_to"] = st.session_state.class_name
                except Exception as error:
                    st.session_state.report["save_error"] = str(error)

    if col2.button("Load sample class", use_container_width=True):
        mark_class(SAMPLE_QUESTION, SAMPLE_SCRIPTS)
        st.session_state.report["sample"] = True

    # ---------- The report for the teacher ----------
    report = st.session_state.get("report")
    if report:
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
            st.caption("Sample results are not saved.")
        elif db is not None:
            st.caption("Not saved. Open your class at the top to save reports and track progress.")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Scripts marked", len(results))
        m2.metric("Correct", len(correct))
        m3.metric("Need support", len(results) - len(correct) - len(unreadable))
        m4.metric("Teacher review", len(unreadable))

        if groups.get("groups"):
            st.markdown('<div class="cc-section">Most common errors</div>', unsafe_allow_html=True)
            # A simple bar chart drawn with HTML, so the full error names always show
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

        if st.session_state.get("errors"):
            with st.expander("Technical details (for troubleshooting)"):
                for line in st.session_state.errors:
                    st.code(line)

def show_progress(history, title):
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
    student = st.selectbox("Choose a student", summary["students"], key=f"student_{title}")
    if student:
        st.table(pd.DataFrame(progress.student_rows(history, student)).set_index("Date"))


with tab_progress:
    if db is not None and st.session_state.get("class_id"):
        try:
            history = store.load_history(db, st.session_state.class_id)
        except Exception as error:
            history = None
            st.error(f"Could not load saved reports: {error}")
        if history == []:
            st.info(f"No saved tests for {st.session_state.class_name} yet. Mark scripts in the "
                    "Mark scripts tab and each report is saved here automatically.")
        elif history:
            show_progress(history, "class")
            with st.expander("Remove a saved test"):
                options = {f'{progress.nice_date(t["date"])}: {t["question"]}': t["id"] for t in history}
                choice = st.selectbox("Test to remove", list(options))
                if st.button("Remove this test"):
                    removed = False
                    try:
                        store.delete_test(db, st.session_state.class_id, options[choice])
                        removed = True
                    except Exception as error:
                        st.error(f"Could not remove the test: {error}")
                    if removed:
                        st.rerun()
    else:
        st.info("Open your class at the top of the page to save reports and track its progress over time.")

    if st.toggle("Show a sample class's progress", key="show_sample_progress"):
        st.caption("Sample data: a made-up class of 8 students over 4 weekly tests.")
        show_progress(progress.SAMPLE_HISTORY, "sample")

st.markdown(
    '<div class="cc-footer">ClassCheck uses Claude to read and check working. '
    'Results are suggestions: the teacher reviews them before sharing with students.</div>',
    unsafe_allow_html=True,
)
