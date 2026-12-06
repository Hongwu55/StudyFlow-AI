# Performance benchmark

Environment: python 3.15.1, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.4, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 19 | 100.0 | 0.063 | 0.594 | 1.056 | 9.228 | 10.547 | 4.98 | 6.522 |
| 30 | 37 | 60.5 | 0.182 | 1.682 | 1.057 | 10.78 | 10.712 | 6.02 | 7.434 |
| 60 | 35 | 33.4 | 0.368 | 2.746 | 1.11 | 12.167 | 11.708 | 7.95 | 7.859 |
| 120 | 40 | 15.9 | 0.755 | 5.359 | 1.334 | 15.354 | 15.476 | 10.43 | 9.456 |
| 500 | 31 | 2.9 | 4.012 | 33.512 | 4.156 | 56.231 | 49.51 | 28.15 | 19.443 |
| 1000 | 17 | 0.8 | 7.178 | 70.337 | 5.786 | 90.908 | 92.475 | 59.07 | 32.323 |

UI: first script run 308.1 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Home | 122.8 | 124.1 | 0 |
| Manage Timetable | 97.2 | 105.8 | 0 |
| AI Chatbot | 76.2 | 85.9 | 0 |
| Reminder Centre | 103.0 | 107.0 | 0 |
| Preferences & Privacy | 78.5 | 193.1 | 0 |
| Technical | 83.1 | 94.1 | 0 |
