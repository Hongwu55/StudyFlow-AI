# Performance benchmark

Environment: python 3.12.15, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.1, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 21 | 100.0 | 0.076 | 0.881 | 1.286 | 38.233 | 22.174 | 3.9 | 7.195 |
| 30 | 38 | 60.5 | 0.214 | 2.577 | 1.143 | 45.68 | 23.417 | 6.33 | 7.586 |
| 60 | 39 | 33.4 | 0.639 | 4.621 | 1.44 | 22.755 | 28.617 | 12.09 | 8.67 |
| 120 | 39 | 15.6 | 1.334 | 13.174 | 2.676 | 54.319 | 39.628 | 13.57 | 12.837 |
| 500 | 22 | 2.3 | 3.825 | 44.944 | 2.904 | 80.213 | 70.739 | 29.71 | 19.457 |
| 1000 | 10 | 0.6 | 7.654 | 96.361 | 5.958 | 167.62 | 142.953 | 57.39 | 34.999 |

UI: first script run 599.1 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Home | 315.1 | 348.8 | 0 |
| Manage Timetable | 153.7 | 154.8 | 0 |
| AI Chatbot | 150.2 | 154.6 | 0 |
| Reminder Centre | 130.3 | 150.8 | 0 |
| Preferences & Privacy | 129.3 | 133.0 | 0 |
| Explainability | 159.4 | 295.4 | 0 |
