# Stage 3 supervisor demonstration (6–8 minutes)

1. **Purpose (30 sec):** FR4/RO2: recommend *when* tasks should be studied, combining Stage 2 priorities with classes, deadlines, study preferences and break constraints.
2. **Existing foundation (45 sec):** Show Dashboard, task data and priority recommendations; prior features remain intact.
3. **Inputs (60 sec):** Create an urgent assignment (2 h), a later quiz (1 h), a fixed lecture for tomorrow, and study preferences 09:00–18:00 with a 15-minute break.
4. **Generate plan (60 sec):** Open **📆 Schedule Recommendations**, choose 7 days and 90 minutes, generate. Point out assigned blocks and conflict avoidance. If capacity is insufficient, show unallocated minutes.
5. **User control (60 sec):** Uncheck one preview block, demonstrate that invalid edited times cannot be saved, then accept a valid plan. Explain the database's transaction recheck.
6. **Persistence (60 sec):** Show accepted blocks on the Dashboard, edit/move a saved block, and remove a block to demonstrate review/adjustment. Restart app if time permits.
7. **Algorithm (60 sec):** Open `src/scheduling_service.py`; outline priority-first greedy allocation, study-window scan, break buffering, fixed events, and task deadline cutoff. Emphasize that it is explainable and *not* trained ML or global optimization.
8. **Verification (60 sec):** Run `python -m pytest -q` and show the actual local result; optionally run `python demo_schedule.py` for reproducible synthetic outputs. Clarify that UI and user evaluation evidence is separate.
9. **Next work (30 sec):** Stage 4 adaptive reminders; Stage 5 LLM chatbot; subsequent integration and SUS/user testing.

**Do not claim:** Global optimality, improved student grades, working background notifications, completed chatbot, or actual user usability data.
