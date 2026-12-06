# Development history

| Version | Content |
|---|---|
| Stage 1 | Streamlit + SQLite foundation: task CRUD, dashboard metrics, fixed events, study preferences, tests. |
| Stage 2 | Explainable weighted priority scoring and ranking (FR2). |
| Stage 3 | Constraint-based study-block recommendations; accept/reschedule/delete sessions (FR4). |
| Stage 4 | Adaptive in-app reminders: priority lead times, snooze/dismiss adaptation, quiet hours (FR3). |
| Stage 5 | Grounded chatbot: offline answers, optional OpenAI LLM with consent, confirmed status changes (FR5). |
| Stage 6 | Evaluation centre: read-only integrity audit, SUS calculator, survey analysis, end-to-end demo. |
| **1.0 (CP2 final)** | See below. |
| **1.1 (public test, December 2026)** | Public test mode for the remote user evaluation: a private, temporary database per visitor (random code in the page address), demo data pre-loaded, 24-hour clean-up, live LLM mode off, test tasks T1–T8 and a questionnaire link in the sidebar (`src/public_mode.py`, [DEPLOYMENT.md](DEPLOYMENT.md)). Google Forms script and CSV importer for the user evaluation and the requirement survey ([GOOGLE_FORMS.md](GOOGLE_FORMS.md)). 292 automated tests. |
| **1.2 (after the user evaluation, 6 December 2026)** | Changes from the user evaluation and the requirement survey: the task and fixed-event pages keep the chosen view after a change (Streamlit tabs jumped back to "Add task" after a deletion); several tasks can be deleted at once (`delete_tasks`, all or nothing); the chatbot answers the participants' example questions (new `feasibility` intent: "Can I finish ... in time?"; "What is due on 10 December?"; "Show me today activity" with classes; "Why is this task more important?" for a named task) and explains how the priority score is formed; optional deadline reminders one week and three days before (Study Preferences, off by default, column added by migration); default longest study block 60 minutes instead of 90. 20 new tests (`tests/test_feedback_changes.py`); 313 tests pass. |
| **1.3 (after a feature-review checklist, 6 December 2026)** | Changes from a written review checklist (the reviewer could not open the live site, so its points were treated as suggestions and checked against the app). Dashboard: getting-started guide, quick actions, today's schedule and tasks first, ask-the-assistant box, progress bar, one status colour scheme (🔴 overdue, 🟠 due soon, 🔵 upcoming, ✅ completed) and a missed-session alert. Tasks: Personal category; filters by priority, due window and category; sort by priority, deadline or newest; duplicate check (same title on the same day) and past-deadline check, each with a "Save anyway" option. Schedule: missed sessions of unfinished tasks are listed with a "Re-plan missed work" button; study days preference (planner and free time skip other days; column added by migration); study-time presets; loading indicators. Fixed events can be edited; overlap messages name the clashing event or study session. Chatbot: statements such as "I have an exam next week" are compared with stored tasks (or become an add-task proposal when a name and date are given); "Move task #2 to Friday 5pm" changes a deadline after confirmation, and "Move my task" asks which task and when; "it" refers to the last task number in the conversation; new `workload` ("How much time should I allocate?") and `cannot_finish` ("I cannot complete my task today") intents; "Help me plan my day" answers for today; priority answers end with a concrete next step; out-of-scope questions are declined politely. Phone layout tidied. 36 new tests (`tests/test_review_changes.py`); 349 tests pass. Not re-evaluated with users. |

## 1.0 — CP2 final version
**Fixes**
* Time-bomb fix: services take an injected clock; three Stage 6 tests had started failing after their fixed date.
* SQL literal `status="Completed"` (identifier quoting) replaced with a proper string literal.
* Chatbot creation regex made robust for quoted titles; date cue selection fixed ("due 10/12 by noon").
* Performance: ranking O(n²) → O(n log n) (1,000 tasks 1.3 s → about 30 ms); planner timeline (60 tasks 2.8 s → under 20 ms).
* Deadline reminder wording follows the task category (an exam reminder no longer says "assignment").
* NFT02 (usability) now passes only when both targets are met: mean SUS ≥ 68 and mean task success ≥ 80%.

**New features**
* Weekly calendar and daily agenda (FR6, previously missing).
* Chatbot: task creation in natural language with date/time parser, free-time, today's-plan, schedule-suggestion and
  task look-up intents; OpenAI-compatible providers including local models; PII redaction; offline fallback.
* Scheduling strategies (priority-first, earliest-deadline-first, auto) with comparison; free-time calculation.
* Productivity insights page and activity log (CP1 effectiveness indicators: completion, on-time, overdue, plan
  coverage, recommendation acceptance, reminder acceptance, chatbot response time and failure rate).
* Privacy and security: data export, erase-all, optional passcode lock, localhost-only server, no usage statistics.
* Evaluation package: AI scenario evaluation, FT/IT/NFT verification catalogue, benchmark, one-command evidence run.

**Quality**
* 282 automated tests (159 inherited + unit tests for new features + Streamlit UI tests + catalogue tests), all passing.
* First-run evidence kept in `docs/evidence/run1_before_fixes/` for comparison with the final run.
