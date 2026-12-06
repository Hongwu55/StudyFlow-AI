# Performance benchmark

Environment: python 3.15.1, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.4, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 19 | 100.0 | 0.325 | 2.837 | 4.851 | 41.87 | 45.009 | 12.24 | 22.402 |
| 30 | 37 | 60.5 | 1.893 | 8.864 | 4.473 | 46.657 | 45.422 | 19.55 | 31.667 |
| 60 | 35 | 33.4 | 1.834 | 12.413 | 4.97 | 52.112 | 54.028 | 25.58 | 35.535 |
| 120 | 40 | 15.9 | 3.695 | 25.086 | 6.082 | 48.1 | 47.143 | 35.7 | 36.697 |
| 500 | 31 | 2.9 | 16.33 | 148.196 | 12.33 | 201.981 | 208.252 | 114.1 | 71.673 |
| 1000 | 17 | 0.8 | 24.229 | 75.422 | 4.763 | 91.774 | 90.742 | 78.73 | 30.51 |

UI: first script run 1416.1 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Home | 323.4 | 327.4 | 0 |
| Manage Timetable | 293.6 | 295.5 | 0 |
| AI Chatbot | 235.3 | 330.2 | 0 |
| Reminder Centre | 237.8 | 248.3 | 0 |
| Productivity Insights | 312.0 | 328.3 | 0 |
| Preferences & Privacy | 262.7 | 264.2 | 0 |
| Technical | 246.3 | 256.2 | 0 |
