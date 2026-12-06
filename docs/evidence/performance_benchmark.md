# Performance benchmark

Environment: python 3.15.1, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.4, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 19 | 100.0 | 0.301 | 2.914 | 4.593 | 44.295 | 44.199 | 17.5 | 21.272 |
| 30 | 37 | 60.5 | 0.93 | 7.827 | 4.958 | 48.934 | 44.425 | 21.17 | 31.472 |
| 60 | 35 | 33.4 | 1.774 | 12.993 | 4.846 | 76.366 | 51.844 | 24.06 | 31.007 |
| 120 | 40 | 15.9 | 3.449 | 24.905 | 5.211 | 45.801 | 45.666 | 26.76 | 39.358 |
| 500 | 31 | 2.9 | 16.235 | 149.201 | 10.94 | 210.6 | 200.446 | 110.28 | 70.074 |
| 1000 | 17 | 0.8 | 33.411 | 324.722 | 15.403 | 397.345 | 416.759 | 233.62 | 118.126 |

UI: first script run 1394.8 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Home | 358.0 | 371.0 | 0 |
| Manage Timetable | 314.5 | 325.8 | 0 |
| AI Chatbot | 272.8 | 308.1 | 0 |
| Reminder Centre | 299.6 | 319.0 | 0 |
| Preferences & Privacy | 284.6 | 297.0 | 0 |
| Technical | 269.7 | 275.0 | 0 |
