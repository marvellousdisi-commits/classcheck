import base64
import html
import io
import json

import anthropic
import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

MODEL = "claude-sonnet-5-5"
BLUE = "#1D4ED8"

# ---------- Page setup ----------
st.set_page_config(page_title="ClassCheck", layout="wide")

# ---------- Look and feel (white and blue, formal) ----------
STYLE = """
<style>
#MainMenu, footer, header {visibility: hidden;}
html, body, [class*="css"] {
    font-family: -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
.block-container {max-width: 1100px; padding-top: 1.5rem;}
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

# ---------- Instructions for Claude ----------
CHECK_INSTRUCTIONS = """You are an experienced Nigerian secondary school maths teacher marking ONE student's script.
You will get the test question and the student's working (as a photo or as typed text).

Check the working step by step. Reply with ONLY a JSON object and no other text:
{
  "readable": true or false,
  "final_answer_correct": true or false,
  "first_wrong_step": "the exact step where the working first goes wrong, or empty if all correct",
  "mistake": "a short general name for the mistake, max 8 words, or empty if correct",
  "explanation": "one simple sentence explaining what went wrong, or what they did well"
}

Rules:
- If you cannot clearly read the working, set "readable" to false. Never guess what is written.
- Skipping steps is fine if the maths is correct.
- Name the mistake in general terms (e.g. "Did not change sign when moving a term") so the same
  mistake gets the same name for different students."""

GROUP_INSTRUCTIONS = """You are helping a Nigerian secondary school maths teacher plan their next lesson.
You will get the test question and a list of students with the mistakes they made.

Group together students who made the same underlying mistake (misconception), even if it is worded differently.
Reply with ONLY a JSON object and no other text:
{
  "summary": "one sentence for the teacher about how the class did overall",
  "groups": [
    {
      "misconception": "short name of the misconception",
      "students": ["names of students in this group"],
      "why_it_happens": "one sentence on why students make this mistake",
      "reteach_tip": "2-3 sentences on how to re-teach this in 5 minutes, with a simple everyday Nigerian example",
      "practice_questions": ["three short practice questions that target this mistake"]
    }
  ]
}
Order the groups from most students to fewest. Every student in the list must appear in exactly one group."""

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


def ask_claude(instructions, content, max_tokens):
    """Send a message to Claude and return its reply as text."""
    response = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        system=instructions,
        messages=[{"role": "user", "content": content}],
    )
    return response.content[0].text


def read_json(text):
    """Pull the JSON object out of Claude's reply."""
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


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
        result = read_json(ask_claude(CHECK_INSTRUCTIONS, content, max_tokens=600))
    except Exception:
        result = {"readable": False, "final_answer_correct": False, "first_wrong_step": "",
                  "mistake": "", "explanation": "Could not check this script. Please review it manually."}
    result["name"] = script["name"]
    return result


def mark_class(question, scripts):
    """Check every script, then group the mistakes for the whole class."""
    results = []
    progress = st.progress(0.0, text="Marking scripts")
    for i, script in enumerate(scripts):
        results.append(check_script(question, script))
        progress.progress((i + 1) / len(scripts), text=f"Marked {i + 1} of {len(scripts)} scripts")
    progress.empty()

    needs_help = [r for r in results if r.get("readable") and (not r.get("final_answer_correct") or r.get("mistake"))]
    groups = {"summary": "All readable scripts were correct.", "groups": []}
    if needs_help:
        lines = "\n".join(f"- {r['name']}: {r['mistake']} ({r['explanation']})" for r in needs_help)
        with st.spinner("Analysing patterns across the class"):
            try:
                groups = read_json(ask_claude(
                    GROUP_INSTRUCTIONS,
                    [{"type": "text", "text": f"Question: {question}\n\nStudents and their mistakes:\n{lines}"}],
                    max_tokens=2500,
                ))
            except Exception:
                groups = {"summary": "The class analysis could not be completed. Individual results are shown below.",
                          "groups": []}

    st.session_state.report = {"question": question, "results": results, "groups": groups}


# ---------- What the teacher fills in ----------
section(1, "Test question")
question = st.text_input("Enter the question the class answered", placeholder="e.g. Solve 3x - 5 = 10")

section(2, "Student scripts")
photos = st.file_uploader(
    "Upload one photo per student",
    type=["jpg", "jpeg", "png", "webp"],
    accept_multiple_files=True,
)
st.caption("Name each photo with the student's name (for example, Ade.jpg) so results are labelled correctly.")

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

if col2.button("Load sample class", use_container_width=True):
    mark_class(SAMPLE_QUESTION, SAMPLE_SCRIPTS)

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

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Scripts marked", len(results))
    m2.metric("Correct", len(correct))
    m3.metric("Need support", len(results) - len(correct) - len(unreadable))
    m4.metric("Teacher review", len(unreadable))

    if groups.get("groups"):
        st.markdown('<div class="cc-section">Most common errors</div>', unsafe_allow_html=True)
        chart = pd.DataFrame({
            "Error": [g["misconception"] for g in groups["groups"]],
            "Students": [len(g["students"]) for g in groups["groups"]],
        })
        st.bar_chart(chart, x="Error", y="Students", color=BLUE, horizontal=True)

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
                st.markdown('<div class="cc-label">Why it happens</div>', unsafe_allow_html=True)
                st.write(g["why_it_happens"])
                st.markdown('<div class="cc-label">How to re-teach it</div>', unsafe_allow_html=True)
                st.write(g["reteach_tip"])
                st.markdown('<div class="cc-label">Practice questions</div>', unsafe_allow_html=True)
                for n, q in enumerate(g["practice_questions"], start=1):
                    st.write(f"{n}. {q}")

    if unreadable:
        st.warning("Please review these scripts manually (photo unclear): "
                   + ", ".join(r["name"] for r in unreadable))

    st.markdown('<div class="cc-section">Individual results</div>', unsafe_allow_html=True)
    st.dataframe(
        pd.DataFrame([{
            "Student": r["name"],
            "Result": "Teacher review" if not r.get("readable")
            else ("Correct" if r.get("final_answer_correct") and not r.get("mistake") else "Needs support"),
            "Error": r.get("mistake", ""),
            "Where it went wrong": r.get("first_wrong_step", ""),
            "Note": r.get("explanation", ""),
        } for r in results]),
        hide_index=True,
        use_container_width=True,
    )

st.markdown(
    '<div class="cc-footer">ClassCheck uses Claude to read and check working. '
    'Results are suggestions: the teacher reviews them before sharing with students.</div>',
    unsafe_allow_html=True,
)
