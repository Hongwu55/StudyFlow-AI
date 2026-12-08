# Demonstration script (8–10 minutes, final presentation / video)

**Before:** fresh database (`$env:STUDYFLOW_DB = "data\demo.sqlite3"`), `python -m streamlit run app.py`, browser at
100% zoom, no real keys visible on screen.

| Time | Page | Action | What to say |
|---|---|---|---|
| 0:00 | — | Title slide | Problem: students juggle deadlines, classes and work; aim: an AI assistant for planning. Objectives RO1–RO3. |
| 0:40 | 🛠️ Explainability (menu bar) | **Load sample demo records** | Fictional data only; everything is stored locally in SQLite. Pages are in the menu bar at the top; the assistant is in the left panel. |
| 1:00 | Dashboard | Point to metrics, overdue warning, today's agenda | FR1 monitoring and FR6 daily view. |
| 1:40 | Task Management | Add "Marketing report", due Friday 17:00, 3 h, importance 4; edit it; show validation error with empty title | FR1 CRUD with validation. |
| 2:40 | Priority Recommendations | Select the top task; show factor chart | FR2: explainable weighted scoring; category does not bias the score. |
| 3:30 | Schedule Recommendations | Strategy **Auto**; generate; untick one block; save | FR4: respects study hours, classes, breaks and deadlines; student stays in control. |
| 4:30 | Weekly Calendar | Show week chart and Tuesday agenda | FR6: classes, sessions and deadlines together. |
| 5:00 | Reminder Centre | Show due reminders; snooze one | FR3: priority-based lead times, adaptation, quiet hours. |
| 5:40 | AI Chatbot | Quick question "What should I prioritise first?"; type "Add task Quiz revision due Thursday 8pm"; **Confirm**; "How much free time do I have?" | FR5: grounded answers; changes need confirmation; optional live LLM with consent. |
| 7:00 | Productivity Insights | Completion, plan coverage, acceptance rates | Effectiveness indicators from CP1 Table 5. |
| 7:40 | Evaluation Centre | Run audit (7/7 PASS); run AI scenario evaluation | Testing evidence: 615 automated tests; FT 27/27, IT 14/14, NFT 16/17 (NFT02 not met: 10 students, task success 88.8%, mean SUS 60.0 < 68). |
| 8:40 | Preferences & Privacy | Show export; explain erase confirmation and passcode | NFR3/NFR4 security and privacy. |
| 9:10 | Slides | Results, limitations, future work | Push notifications, mobile app, learned priority weights, calendar sync. |
