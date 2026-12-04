# Stage 2 supervisor demonstration (approximately 5–7 minutes)

**Project:** AI-Powered Student Productivity and Schedule Management System

**Scope:** Stage 1 foundation + Stage 2 explainable task-prioritization model.

1. **Opening (30 sec):** Explain that Stage 2 implements RO2 / FR2. Stage 1 database and task CRUD remain unchanged; the score is calculated dynamically.
2. **Dashboard (45 sec):** Point out the ranked task recommendations, top task and generated explanation.
3. **Priority Recommendations (60 sec):** Display High/Medium/Low counts, ranked task table, and a selected task's five-factor breakdown. Clearly state that user importance/difficulty are manual inputs and the ranking is rules + weighted scoring, not a pretrained ML predictor.
4. **Change a deadline (60 sec):** In Task Management, edit an assignment to a much earlier deadline. Open Priority Recommendations again. The urgency and ranking should update automatically.
5. **Complete a task (45 sec):** Mark it Completed. It should no longer be an active recommendation, and its impact on nearby deadline congestion should disappear.
6. **Show source (60 sec):** Open `src/priority_service.py`; explain deadline urgency, weighted factors and score thresholds. Mention why the duration penalty is limited to 2 points.
7. **Evidence (45 sec):** Run `python -m pytest -q`, show **50 passed** from local execution if confirmed. Optionally show `python demo_priority.py` and the benchmark.
8. **Next stage (30 sec):** The future schedule recommendation module will use current priority scores together with fixed class events, time constraints and preferences.

**Avoid claiming:** The model is trained ML, that rankings predict student grades, that user-effectiveness data has already been collected, or that reminders/chatbot/scheduling are finished.
