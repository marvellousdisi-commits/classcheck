# ClassCheck

**Class-wide error analysis for secondary school mathematics teachers in Nigeria.**

A teacher photographs the class's handwritten maths scripts. ClassCheck uses Claude to check every student's working step by step, then shows the teacher which mistakes the whole class is making, who made them, and how to re-teach each one.

**Live app:** https://stepcheck-org.streamlit.app
Tap **Load sample class** to see a full report without uploading anything.

---

## The problem

Nigeria's National Policy on Education recommends one teacher for every 40 secondary school students. Studies of public schools find maths teachers responsible for far more:

| Source | Location | Maths teacher : students |
| --- | --- | --- |
| National Policy on Education (recommended) | Nigeria | 1 : 40 |
| [Farayola & Salaudeen, 2016](https://nigeriareposit.nln.gov.ng/bitstreams/986fc497-4f5a-4494-a926-59feb9aeba60/download) | Oyo metropolis, public schools | 1 : 237 |
| [Bot & Caleb](https://irepos.unijos.edu.ng/jspui/bitstream/123456789/1448/1/A%20Study%20on%20Quantity%20and%20Quality%20of%20Mathematics%20Teachers%20in.pdf) | Central Plateau State, public schools | 1 : 233 |

With classes this size, teachers cannot check every student's working by hand. Students get a mark, not feedback: they learn *that* they were wrong, not *which step* went wrong. The same mistakes repeat until WAEC.

**From our teacher interview:** a secondary school maths teacher told us she teaches almost 100 students and that marking takes about half a day, even when she uses multiple-choice questions. Multiple choice is faster to mark, but it hides *why* a student got a question wrong.

## Existing solutions and the gap

AI grading of handwritten maths already exists in research and in other countries, but it is built for well-resourced university courses or for individual students. Answer apps solve the problem *for* the student and tell the teacher nothing.

No tool we found gives a Nigerian secondary school maths teacher a **class-wide picture of mistakes** from phone photos of handwritten scripts, with the teacher kept in control. That is the gap ClassCheck fills.

## What ClassCheck does

1. **Add the question.** Type it, or snap a photo of the question paper. Claude reads it, and the teacher confirms the text.
2. **Add the scripts.** One phone photo per student. Claude reads the student's name from the top of the script, so there is no renaming photos.
3. **Mark scripts.** Claude checks each script step by step and finds the exact step where the working first goes wrong.
4. **Class report.** ClassCheck groups students by the underlying mistake and shows:
   - a one-sentence summary of how the class did
   - the most common errors and how many students made each one
   - which students made each error
   - why the mistake happens, how to re-teach it in 5 minutes with an everyday Nigerian example, and three practice questions
   - every student's result, error, and the step where it went wrong

**The teacher stays in control.** Scripts that cannot be read clearly are flagged for **teacher review** instead of guessed, and the report is a suggestion the teacher reviews before sharing with students.

## How Claude is used

| Step | What Claude does |
| --- | --- |
| Read the question | Reads a printed or handwritten question from a photo |
| Check each script | Reads handwritten working from a phone photo, checks it step by step, finds the first wrong step, names the mistake in general terms, and reads the student's name |
| Analyse the class | Groups students by underlying misconception (even when worded differently), explains why it happens, and writes a short re-teaching plan with practice questions |

Claude returns each result as a structured form (tool use), so the app can count, group and display results reliably. If the class analysis fails, the app falls back to grouping students by error name, so the teacher always gets a report.

## Try it

- **Sample class:** open the [live app](https://stepcheck-org.streamlit.app) and tap **Load sample class** (8 students, question: Solve 3x - 5 = 10).
- **Your own scripts:** write a question and a few answers on paper, put a name at the top of each, photograph them, and upload.

## Run it yourself

```
pip install -r requirements.txt
```

Create `.streamlit/secrets.toml` with your Claude API key:

```
ANTHROPIC_API_KEY = "your-key-here"
```

Then run:

```
streamlit run app.py
```

## Built with

- [Claude](https://www.anthropic.com/claude) (Claude API, vision and tool use)
- Python and [Streamlit](https://streamlit.io), hosted on Streamlit Community Cloud
- Pillow (shrinks phone photos before upload to save data)

## Limitations

- One question per test for now.
- Questions that depend on diagrams (graphs, constructions, bearings) are harder to read from photos and need more testing.
- Very messy handwriting or poor photos are flagged for teacher review.

## What's next

- Mark full tests with several questions at once
- Download or share the class report (PDF or WhatsApp)
- Track each student's progress across tests
- Extend to Physics and Chemistry calculations, which use the same step-by-step working

## Privacy

ClassCheck handles students' names and work. Photos are sent to Claude only to check the working and are not stored by the app. Schools should get the right permissions before using real student scripts.

## Team

- **Disi Marvellous** (builder)
- **Joy Bassey** (researcher)
- **Miracle Godson** (researcher)

Built for the Claude Builder Club build, December 2026.
