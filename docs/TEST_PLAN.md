# Test and evaluation plan

| Level | What is checked | Where | Command |
|---|---|---|---|
| Unit tests | validation, scoring, planner, reminders, parser, privacy helpers, security | `tests/test_*.py` | `python -m pytest -q` |
| UI tests | all 11 pages render; forms, chatbot confirmation, schedule saving, passcode, erase | `tests/test_app_ui.py` (Streamlit AppTest) | included in pytest |
| AI feature evaluation | prioritisation (11 cases + 321 dominance pairs), scheduling (6 CP1 scenarios + 300 random workloads, 3 strategies), reminders (12 cases), chatbot (50 intents, 15 creation commands, 8 factual checks, safety, response time) | `evaluation/ai_scenarios.py` | `python -m evaluation.ai_scenarios` |
| Functional tests (FT01–FT27) | each FR1–FR6 function against its expected output | `evaluation/verification.py` | `python -m evaluation.verification` |
| Integration tests (IT01–IT14) | modules working together, incl. UI ↔ services ↔ SQLite and simulated LLM API | same | same |
| Non-functional tests (NFT01–NFT17) | usability, performance, security, privacy, reliability, maintainability, scalability, fairness | same | same |
| Performance benchmark | timings at 10–1,000 tasks; page response | `evaluation/benchmark.py` | `python -m evaluation.benchmark` |
| Usability study | SUS, task success, perceived effectiveness (real participants) | `docs/USER_EVALUATION_GUIDE.md` | `python -m evaluation.analyze_user_survey --input …` |

**Principles.** Expected outcomes come from the requirements and documented rules, not from observed outputs.
Synthetic data only, in temporary databases. Scheduling results are checked by an independent constraint checker
(`evaluation/common.py: schedule_violations`) rather than the planner's own validation. All runs use a fixed
reference time (Monday 7 Dec 2026, 08:00 MYT), so results are reproducible. First-run results before fixes are kept
in `docs/evidence/run1_before_fixes/`.

**Pass criteria.** Functional and integration tests: expected output observed. Performance: priority p95 < 100 ms
(120 tasks); schedule p95 < 2 s (60 tasks, 20 events); DB list p95 < 50 ms (500 tasks); chatbot p95 < 500 ms;
median page switch < 1 s; 1,000 tasks ranked < 1 s. Reliability: 0 unexpected errors in 400 random operations and
7/7 audit checks. Usability: mean SUS ≥ 68 and task success ≥ 80%.

**Manual checklist before the demo.** Launch with `python -m streamlit run app.py`; load demo records; walk through
`docs/DEMO_SCRIPT.md`; check that the browser shows no error; if a live LLM key is available, ask two questions with
consent ticked and record the response time shown under each answer.
