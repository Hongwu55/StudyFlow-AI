# StudyFlow AI — AI-Powered Student Productivity and Schedule Management System

Capstone Project 2 — final prototype (version 1.4; see `docs/CHANGELOG.md`).
A single-user, local web application (Streamlit + SQLite) that helps university students
manage academic tasks and study time with four intelligent features. For the user evaluation it can also run as a
public test website where every visitor gets private, temporary data ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).

| # | Feature (CP1 requirement) | How it works |
|---|---|---|
| FR1 | Task management | Create, edit, complete, delete (several at once), search, filter (progress, priority, due window, category), sort and monitor tasks, including personal activities. Duplicate and past-deadline checks; one status colour scheme (🔴 overdue, 🟠 due soon, 🔵 upcoming, ✅ completed). |
| FR2 | Intelligent task prioritisation | Explainable weighted score: urgency 0.55, importance 0.25, nearby-deadline workload 0.12, difficulty 0.08, duration −0.02 → High / Medium / Low with a reason and a factor chart. |
| FR3 | Adaptive reminders | In-app deadline and study-session reminders. Lead times depend on priority (High 24 h/3 h/30 min, Medium 3 h/30 min, Low 30 min), optionally also 1 week and 3 days before, adapt to snoozes/dismissals, respect quiet hours. |
| FR4 | Personalised schedule suggestions | Constraint-based planner (study hours and days, breaks, classes, saved sessions, deadlines); missed sessions can be re-planned in one click; classes can be edited and clashes are named. Strategies: priority-first, earliest-deadline-first and **auto** (keeps whichever fits more work). Students review/edit before saving. |
| FR5 | AI chatbot | Natural-language questions and commands grounded on the student's data: priorities, deadlines, free time, today's plan, schedule suggestions, task look-up, daily study time, what to do when a task cannot be finished, **"Add task … due Friday 5pm"**, **"I have an exam on Monday 9am"**, **"Move task #2 to Friday 5pm"** and **"Mark task #3 complete"** (always confirmed first; missing details are asked for). Optional live LLM (any OpenAI-compatible API, including local models) with consent and redaction. |
| FR6 | Calendar / daily view | Weekly calendar chart of classes, study sessions and deadlines plus a daily agenda. |
| — | Productivity insights | Completion and on-time rates, plan coverage, recommendation and reminder acceptance, chatbot response time (CP1 effectiveness indicators). |
| — | Evaluation centre | Read-only integrity audit, reproducible AI scenario evaluation, SUS calculator. |
| — | Privacy & security | Local storage only, optional passcode lock, localhost-only server, export-all and erase-all, no identity fields, API key never stored. |

## 1. Install and run (Windows / VS Code)

Open the folder that contains `app.py` in VS Code → **Terminal → New Terminal**.

```powershell
python --version                      # 3.11 or newer
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open <http://localhost:8501>. In the sidebar, click **Load sample demo records** to try the app with fictional data.
Stop with `Ctrl + C`.

### Keeping data from an earlier stage
The database is now `data/studyflow.sqlite3`. To keep data from an earlier prototype, stop both apps and copy
the old `data/stage1.sqlite3` to `data/studyflow.sqlite3` (the schema upgrades itself; nothing is deleted).
Alternatively point the app at any file: `$env:STUDYFLOW_DB = "C:\path\to\stage1.sqlite3"`.

### Optional settings (environment variables, see `.env.example`)

| Variable | Purpose |
|---|---|
| `STUDYFLOW_DB` | Database file location (default `data/studyflow.sqlite3`). |
| `STUDYFLOW_PASSCODE` | Lock the app with a passcode on a shared computer (5 wrong attempts → 60 s lockout). |
| `STUDYFLOW_LLM_API_KEY` (or `OPENAI_API_KEY`) | Key for live LLM chatbot answers. |
| `STUDYFLOW_LLM_BASE_URL` | Any OpenAI-compatible endpoint, e.g. `https://api.openai.com/v1` or a local `http://localhost:11434/v1` (Ollama, no key needed). |
| `STUDYFLOW_LLM_MODEL` | Model name (default `gpt-4o-mini`). |

```powershell
$env:STUDYFLOW_LLM_API_KEY = "your-key"      # never commit or screenshot real keys
python -m streamlit run app.py
```

Live mode is used only when a key (or local endpoint) is set **and** the consent box on the chatbot page is ticked.
Without them the chatbot runs in its offline mode: deterministic natural-language rules grounded on your data, labelled "not an LLM".

## 2. Using the chatbot

Try: `What should I prioritise first?` · `What is due this week?` · `How much free time do I have?` ·
`What's my plan for today?` · `Suggest a study plan for this week` · `When is the database lab due?` ·
`Add task Physics lab report due Friday 5pm, 2 hours, important` · `Mark task #3 complete` · `Reopen task #3` ·
`Help me plan my day` · `How much time should I allocate to studying?` · `I have an exam next week` ·
`Move task #2 to Friday 5pm` · `I cannot complete my task today`.

Changes are never applied directly: the chatbot shows a proposal and the student clicks **Confirm change** or **Cancel**.

## 3. Tests and evidence

```powershell
python -m pytest -q                       # 388 automated tests (unit, integration, UI via Streamlit AppTest)
python -m evaluation.run_all              # regenerates all Chapter 4 evidence in docs/evidence/ (about 3–4 min)
python -m evaluation.ai_scenarios         # AI feature evaluation only
python -m evaluation.verification         # functional / integration / non-functional test tables only
python -m evaluation.benchmark            # performance at 10–1,000 tasks
```

All evaluations use synthetic data in temporary databases; your own database is never opened.
User-study results are never generated. Collect real responses with the two Google Forms
([docs/GOOGLE_FORMS.md](docs/GOOGLE_FORMS.md), [docs/USER_EVALUATION_GUIDE.md](docs/USER_EVALUATION_GUIDE.md)), then run

```powershell
python -m evaluation.google_forms evaluation --input "<user evaluation responses>.csv"
python -m evaluation.analyze_user_survey --input data/user_evaluation_responses.csv
python -m evaluation.google_forms requirements --input "<requirement survey responses>.csv"
python -m evaluation.survey_report       # writes docs/SURVEY_RESULTS.md from the summaries
```

Results of the two real surveys (22 requirement-survey respondents, 10 evaluation participants), as anonymised
totals: [docs/SURVEY_RESULTS.md](docs/SURVEY_RESULTS.md) and section 4 of the Evaluation Centre.

## 4. Project structure

```
app.py                     Streamlit user interface (11 pages)
seed_demo.py               fictional demo data
deploy/streamlit_app.py    entry point of the public test website (Streamlit Community Cloud)
src/                       service layer (no Streamlit imports)
  storage.py               SQLite schema, MYT clock, activity log
  task_service.py          FR1 task CRUD and validation
  priority_service.py      FR2 explainable priority scoring
  scheduling_service.py    FR4 constraint-based planner (priority / EDF / auto)
  reminder_service.py      FR3 adaptive reminders
  chatbot_service.py       FR5 offline NLU, task creation parser, live LLM client
  calendar_service.py      FR6 weekly calendar and daily agenda
  insights_service.py      productivity and effectiveness indicators
  event_service.py, preference_service.py, data_service.py, security.py, evaluation_service.py
evaluation/                reproducible evaluation (AI scenarios, verification catalogue, benchmark, survey analysis)
tests/                     pytest suite
docs/                      architecture, algorithms, test plan, demo script, user-evaluation guide, deployment,
                           Google Forms, HPC model-training plan, evidence
```

## 5. Limitations

Single-user local prototype; reminders appear only while the app is open (no phone/OS push notifications);
the planner is a greedy heuristic, not a globally optimal optimiser; priority weights are design values, not learned
from data; the offline chatbot understands supported phrasings only; live LLM answers depend on the provider and
must be checked by the student. See `docs/DESIGN_DECISIONS.md`.
