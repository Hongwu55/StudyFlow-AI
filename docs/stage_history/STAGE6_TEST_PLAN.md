# Stage 6 — Integration, Verification, Evaluation Test Plan

**Purpose:** Complete RO3 evidence collection without confusing automated tests, synthetic demo results, and genuine student evaluation.

## A. Automated regression tests (developer testing)

Run `python -m pytest -q`. The suite covers Stages 1–5 plus Stage 6 integration and audit checks. Report actual PASS/FAIL counts from your local machine. A passing unit test does not establish that the Streamlit interface works.

## B. Read-only database integrity audit

Open **🔬 Evaluation Centre**, click **Run data integrity audit**, examine SYS01–SYS07, and export CSV/JSON. Checks cover foreign keys, priority score validity, completed-task handling, future study block conflicts/deadlines/breaks, overbooking and active reminder references. The audit is not a holistic security or usability assessment; data changes elsewhere in the application can require re-running the audit.

Record observed statuses using: test ID, preconditions, expected result, actual result, PASS/FAIL, defect ID, tester and timestamp. Avoid screenshots showing API keys or personal task contents.

## C. End-to-end integration scenario

Use **synthetic tasks** in the UI: (1) create urgent and later assignments, (2) save a lecture, (3) set available study hours, (4) compare priorities, (5) generate and accept a schedule, (6) check reminders, (7) ask offline chatbot about task priorities, (8) mark one task complete through the chatbot and **confirm**, (9) verify priority list, saved sessions and reminders update, (10) rerun the data-integrity audit. Test a negative case: cancel a chatbot status proposal and ensure the record does not change.

`python demo_stage6.py` runs an isolated **synthetic backend** scenario. The benchmark (`python benchmark_stage6.py`) measures synthetic priority/scheduling timing on the computer used; measurements will vary. Neither script sends live LLM requests.

## D. Functional/Integration traceability (report-friendly)

| ID | Requirement | Core evidence | Success criterion |
|---|---|---|---|
| FR1 | Task CRUD | test_tasks.py + UI walkthrough | Valid create/edit/delete/complete persist |
| FR2 | Prioritization | test_priority.py + ranking demo | Score explanation and deterministic priority recalculation |
| FR3 | Adaptive reminders | test_reminders.py + reminder UI | Alerts react to changes and support actions |
| FR4 | Schedule suggestions | test_scheduling.py + saved sessions | Proposed slots respect deadlines and fixed events |
| FR5 | Chatbot interaction | test_chatbot.py + live/manual test | Answers are grounded; changes require confirmation |
| FR6 | Calendar view | test_events_preferences.py + UI | Fixed-event conflicts rejected; sessions visible |
| INT1 | Cross-module updates | test_stage6_evaluation.py + UI scenario | Changes reconcile with dependent services |
| NFR1 | Response time | benchmark_stage6.py + manual app/API timing | Record observed distribution and chosen targets |
| NFR2 | Privacy controls | chatbot tests + live API consent check | No remote call without key AND consent |
| NFR3 | Usability | real student SUS study | Analyze actual SUS responses; no invented participants |

## E. Manual Streamlit browser acceptance (still required)

- [ ] Application starts on Windows and shows all pages.
- [ ] Existing Stage 5 database remains intact after upgrade.
- [ ] Task add/update/delete, priority and schedule views render.
- [ ] Fixed-event conflict and schedule conflict error messages are clear.
- [ ] Reminder Centre supports due alerts and Snooze/Dismiss/Acknowledge.
- [ ] Chatbot offline preview matches saved records; Cancel does not mutate data.
- [ ] Live LLM mode works *only* with configured API key, consent and access (if available).
- [ ] Evaluation Centre displays seven integrity checks and downloads valid JSON/CSV.
- [ ] SUS calculator gives 100 for alternating [5,1,...], 0 for [1,5,...], 50 for all 3.
- [ ] Core data persists across app restart.

## F. Limitations to report

- Offline answers are deterministic and **not LLM-generated**; live LLM quality/latency remains unverified without API access.
- In-app reminder delivery requires the app to be opened, refreshed or rerun; background pushes are unavailable.
- Single-user local prototype does not supply production multi-user authentication.
- Rule-based priorities and greedy scheduling heuristics are explainable but not necessarily globally optimal.
- User productivity and well-being improvements cannot be inferred without an appropriately designed user study.
