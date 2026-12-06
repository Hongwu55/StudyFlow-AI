# Performance benchmark

Environment: python 3.15.1, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.4, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 16 | 100.0 | 0.062 | 0.261 | 1.719 | 14.262 | 14.979 | 4.17 | 7.191 |
| 30 | 52 | 100.0 | 0.192 | 2.119 | 1.173 | 14.12 | 14.424 | 8.12 | 9.044 |
| 60 | 64 | 69.9 | 0.448 | 5.381 | 1.339 | 21.308 | 18.426 | 9.17 | 12.194 |
| 120 | 62 | 33.7 | 0.934 | 7.918 | 1.94 | 22.274 | 21.322 | 14.32 | 12.54 |
| 500 | 65 | 8.0 | 4.463 | 34.376 | 4.337 | 50.956 | 56.709 | 65.34 | 28.574 |
| 1000 | 64 | 3.9 | 7.869 | 56.601 | 5.552 | 89.488 | 84.892 | 69.09 | 44.78 |

UI: first script run 396.0 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Dashboard | 91.3 | 93.9 | 0 |
| Task Management | 74.5 | 78.6 | 0 |
| Priority Recommendations | 102.7 | 108.2 | 0 |
| Schedule Recommendations | 79.6 | 80.1 | 0 |
| Weekly Calendar | 102.9 | 112.2 | 0 |
| Reminder Centre | 101.9 | 117.6 | 0 |
| AI Chatbot | 75.9 | 76.4 | 0 |
| Productivity Insights | 97.1 | 97.3 | 0 |
| Evaluation Centre | 83.0 | 84.9 | 0 |
| Fixed Schedule | 78.7 | 96.2 | 0 |
| Preferences & Privacy | 83.9 | 94.4 | 0 |
