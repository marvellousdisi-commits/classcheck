import base64

import anthropic
import streamlit as st

# ---------- Page setup ----------
st.set_page_config(page_title="StepCheck", page_icon="🧮")
st.title("🧮 StepCheck")
st.write("**Show me your working. I'll show you where you went wrong.**")

# ---------- Connect to Claude (key is read from secrets) ----------
client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])

# ---------- Instructions for Claude (the "tutor brain") ----------
TUTOR_INSTRUCTIONS = """You are a patient Nigerian maths tutor helping secondary school students prepare for WAEC.
The student will give you a maths question and their own working (typed, or as a photo of their notebook).

Your job:
1. Check each step of their working, in order.
2. Say which steps are correct, then point to the FIRST step where they went wrong.
3. Explain that one mistake simply. Use everyday Nigerian examples where they help.
4. Do NOT give the final answer. Give a hint for the next step instead.
5. End with ONE similar practice question for them to try on their own.

If all the working is correct, congratulate them and give a slightly harder question.
Keep it short, friendly and clear. Use simple English."""

# ---------- What the student fills in ----------
question = st.text_area("1. Type the maths question", placeholder="e.g. Solve 3x - 5 = 10")
working = st.text_area("2. Type your working (each step on a new line)",
                       placeholder="3x = 10 - 5\n3x = 5\nx = 5/3")
photo = st.file_uploader("…or upload a photo of your working", type=["jpg", "jpeg", "png", "webp"])

# ---------- When the button is pressed ----------
if st.button("Check my working ✅"):
    if not question:
        st.warning("Please type the question first.")
    elif not working and not photo:
        st.warning("Please type your working or upload a photo of it.")
    else:
        # Build the message we send to Claude
        content = []
        if photo:
            image_data = base64.standard_b64encode(photo.getvalue()).decode("utf-8")
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": photo.type, "data": image_data},
            })
        content.append({
            "type": "text",
            "text": f"Question: {question}\n\nMy working:\n{working or '(see photo)'}",
        })

        with st.spinner("Checking your steps…"):
            response = client.messages.create(
                model="claude-sonnet-5-5",
                max_tokens=1000,
                system=TUTOR_INSTRUCTIONS,
                messages=[{"role": "user", "content": content}],
            )

        st.markdown(response.content[0].text)
