"""Turning saved tests into a class progress view."""
import html
from collections import Counter
from datetime import date, datetime

# A made-up class history, so anyone can see the progress page without saving real tests
_SAMPLE = [
    ("2026-11-13", "Solve 3x - 5 = 10", {
        "Ade": "Sign not changed when moving", "Chidi": "Sign not changed when moving",
        "Dayo": "Wrong operation on the coefficient", "Gift": "Wrong operation on the coefficient",
        "Hassan": "Divided only some terms"}),
    ("2026-11-20", "Solve 2x + 7 = 1", {
        "Ade": "Sign not changed when moving", "Chidi": "Sign not changed when moving",
        "Gift": "Wrong operation on the coefficient", "Hassan": "Divided only some terms"}),
    ("2026-11-27", "Solve 5x - 3 = 2x + 9", {
        "Chidi": "Sign not changed when moving", "Hassan": "Collected like terms wrongly"}),
    ("2026-12-04", "Solve 4(x - 2) = 12", {
        "Hassan": "Brackets not expanded fully"}),
]
_STUDENTS = ["Ade", "Bisi", "Chidi", "Dayo", "Emeka", "Fatima", "Gift", "Hassan"]
SAMPLE_HISTORY = [
    {"id": i, "question": q, "summary": "", "date": d,
     "results": [{"student": s, "status": "support" if s in wrong else "correct",
                  "mistake": wrong.get(s, ""), "misconception": wrong.get(s, ""), "wrong_step": ""}
                 for s in _STUDENTS]}
    for i, (d, q, wrong) in enumerate(_SAMPLE, start=1)
]


def to_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value)[:10]).date()


def nice_date(value):
    d = to_date(value)
    return f"{d.day} {d.strftime('%b')}"


def summarize(history):
    """Work out everything the progress page shows."""
    tests = []
    for t in history:
        total = len(t["results"])
        correct = sum(1 for r in t["results"] if r["status"] == "correct")
        tests.append({"id": t["id"], "date": nice_date(t["date"]), "question": t["question"],
                      "total": total, "correct": correct,
                      "pct": round(100 * correct / total) if total else 0})

    # Students who needed support in at least 2 of the last 3 tests
    recent = history[-3:]
    attention = []
    for student in sorted({r["student"] for t in recent for r in t["results"]}):
        misses = [r for t in recent for r in t["results"] if r["student"] == student and r["status"] == "support"]
        if len(misses) >= 2:
            errors = list(dict.fromkeys((r["misconception"] or r["mistake"] or "Other error") for r in misses))
            attention.append({"student": student, "misses": len(misses), "of": len(recent), "errors": errors})
    attention.sort(key=lambda a: -a["misses"])

    errors = Counter((r["misconception"] or r["mistake"] or "Other error")
                     for t in history for r in t["results"] if r["status"] == "support")
    students = sorted({r["student"] for t in history for r in t["results"]})
    return {"tests": tests, "attention": attention, "errors": errors.most_common(), "students": students}


def headline(s):
    tests = s["tests"]
    if len(tests) < 2:
        return "1 test saved. Mark another test with this class to start seeing progress."
    first, last = tests[0]["pct"], tests[-1]["pct"]
    if last > first:
        move = f"rose from {first}% to {last}%"
    elif last < first:
        move = f"fell from {first}% to {last}%"
    else:
        move = f"stayed at {last}%"
    return f"Correct answers {move} over {len(tests)} tests."


def tests_html(s):
    rows = "".join(
        f'<div class="cc-prog-row"><div class="cc-prog-date">{html.escape(t["date"])}</div>'
        f'<div class="cc-prog-q">{html.escape(t["question"])}</div>'
        f'<div class="cc-bar-track"><div class="cc-bar" style="width:{t["pct"]}%"></div></div>'
        f'<div class="cc-prog-n">{t["correct"]} of {t["total"]} ({t["pct"]}%)</div></div>'
        for t in s["tests"])
    return f'<div class="cc-prog">{rows}</div>'


def attention_html(s):
    if not s["attention"]:
        return '<p class="cc-muted">No student needed support in 2 or more of the last 3 tests.</p>'
    items = "".join(
        f'<div class="cc-att"><div class="cc-att-name">{html.escape(a["student"])}'
        f'<span class="cc-badge">needed support in {a["misses"]} of the last {a["of"]} tests</span></div>'
        f'<div class="cc-att-errors">{html.escape(", ".join(a["errors"]))}</div></div>'
        for a in s["attention"])
    return f'<div class="cc-atts">{items}</div>'


def errors_html(s):
    if not s["errors"]:
        return '<p class="cc-muted">No errors recorded yet.</p>'
    most = s["errors"][0][1]
    return "".join(
        f'<div class="cc-bar-row"><div class="cc-bar-label">{html.escape(name)}</div>'
        f'<div class="cc-bar-track"><div class="cc-bar" style="width:{n / most * 100:.0f}%"></div></div>'
        f'<div class="cc-bar-count">{n}</div></div>'
        for name, n in s["errors"])


def student_rows(history, student):
    label = {"correct": "Correct", "support": "Needs support", "review": "Teacher review"}
    rows = []
    for t in history:
        for r in t["results"]:
            if r["student"] == student:
                rows.append({"Date": nice_date(t["date"]), "Question": t["question"],
                             "Result": label.get(r["status"], r["status"]),
                             "Error": r["misconception"] or r["mistake"] or ""})
    return rows
