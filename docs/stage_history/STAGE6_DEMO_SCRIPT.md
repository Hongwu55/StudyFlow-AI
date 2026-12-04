# Stage 6 Supervisor Demonstration (6–8 minutes)

**Preparation:** Back up Stage 5 data. Use a fresh or synthetic demo database, not identifiable participant records. Keep secrets out of your screenshots. Run `python -m pytest -q` and `python demo_stage6.py` in VS Code before presenting.

1. **Scope (40 seconds):** "Stage 6 evaluates integration and prepares evidence for RO3. No real student usability results have been collected by these scripts."
2. **Full workflow (2 minutes):** Create an assignment and lecture; show priority, generate/safe a study block, check reminder, ask offline chatbot about it. Emphasize that the chatbot must not invent data.
3. **Confirmation safety (50 seconds):** Request `Mark task #ID complete`, cancel and show unchanged data; then request again, confirm, and observe updated priority and scheduling views.
4. **Evaluation Centre (60 seconds):** Run the read-only database audit, explain the seven invariants, download the CSV/JSON. An audit PASS is a snapshot, not the entire system's verification.
5. **Developer test evidence (50 seconds):** Run `python -m pytest -q`, review actual PASS count, then run synthetic `demo_stage6.py` and `benchmark_stage6.py`. Clearly identify synthetic versus real results.
6. **User study (60 seconds):** Show the blank SUS CSV template, the planned 10–15 student protocol, and `analyze_user_survey.py` (not runnable for final results until you collect real responses).
7. **Limitations (30 seconds):** Local-only multi-user security, in-app reminders, live LLM credentials/consent, constraints of heuristic scheduling.
