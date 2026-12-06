# Performance benchmark

Environment: python 3.15.1, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.4, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 19 | 100.0 | 0.342 | 2.68 | 4.3 | 40.212 | 40.368 | 24.67 | 31.523 |
| 30 | 37 | 60.5 | 0.982 | 8.568 | 4.548 | 43.767 | 43.748 | 18.64 | 28.612 |
| 60 | 35 | 33.4 | 1.832 | 11.794 | 5.533 | 54.732 | 51.559 | 26.5 | 35.903 |
| 120 | 40 | 15.9 | 3.479 | 25.267 | 5.412 | 62.503 | 48.779 | 67.91 | 38.508 |
| 500 | 31 | 2.9 | 14.762 | 151.189 | 10.274 | 213.048 | 204.75 | 126.11 | 71.869 |
| 1000 | 17 | 0.8 | 28.21 | 314.3 | 15.831 | 390.18 | 407.098 | 205.42 | 107.656 |

UI: first script run 1355.5 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Dashboard | 333.4 | 338.0 | 0 |
| Task Management | 245.3 | 249.0 | 0 |
| Fixed Schedule | 239.5 | 241.1 | 0 |
| Schedule Recommendations | 261.1 | 261.2 | 0 |
| Weekly Calendar | 490.9 | 510.2 | 0 |
| AI Chatbot | 233.5 | 256.4 | 0 |
| Reminder Centre | 250.5 | 255.2 | 0 |
| Priority Recommendations | 301.4 | 392.2 | 0 |
| Productivity Insights | 329.6 | 334.4 | 0 |
| Preferences & Privacy | 267.2 | 391.0 | 0 |
| Evaluation Centre | 257.4 | 316.5 | 0 |
