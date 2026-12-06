# Performance benchmark

Environment: python 3.15.1, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.4, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 19 | 100.0 | 0.289 | 2.647 | 4.441 | 43.07 | 43.706 | 15.55 | 20.334 |
| 30 | 37 | 60.5 | 0.669 | 6.632 | 3.995 | 47.713 | 74.255 | 19.92 | 32.04 |
| 60 | 35 | 33.4 | 1.779 | 12.198 | 4.76 | 50.75 | 57.304 | 26.95 | 46.017 |
| 120 | 40 | 15.9 | 3.774 | 23.579 | 5.594 | 49.619 | 59.19 | 34.13 | 33.239 |
| 500 | 31 | 2.9 | 14.248 | 137.749 | 9.722 | 196.17 | 210.89 | 122.85 | 72.299 |
| 1000 | 17 | 0.8 | 30.738 | 318.857 | 16.561 | 366.124 | 404.461 | 322.37 | 120.428 |

UI: first script run 1419.3 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Home | 329.9 | 348.9 | 0 |
| Manage Timetable | 271.3 | 314.7 | 0 |
| AI Chatbot | 242.2 | 288.3 | 0 |
| Reminder Centre | 268.6 | 295.0 | 0 |
| Preferences & Privacy | 256.5 | 258.1 | 0 |
| Technical | 291.0 | 372.3 | 0 |
