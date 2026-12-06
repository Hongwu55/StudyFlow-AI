# Performance benchmark

Environment: python 3.15.1, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.4, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 16 | 100.0 | 0.096 | 0.436 | 1.529 | 6.038 | 10.21 | 3.58 | 6.992 |
| 30 | 52 | 100.0 | 0.19 | 2.222 | 1.299 | 9.177 | 20.221 | 8.61 | 18.055 |
| 60 | 64 | 69.9 | 0.955 | 6.987 | 1.873 | 7.545 | 11.774 | 6.91 | 8.237 |
| 120 | 62 | 33.7 | 0.795 | 5.914 | 1.458 | 6.553 | 14.551 | 12.0 | 10.95 |
| 500 | 65 | 8.0 | 4.597 | 22.354 | 2.714 | 11.815 | 34.182 | 29.26 | 19.177 |
| 1000 | 64 | 3.9 | 30.595 | 167.977 | 16.936 | 71.147 | 252.669 | 217.47 | 143.285 |

UI: first script run 1332.5 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Dashboard | 216.5 | 238.9 | 0 |
| Task Management | 194.4 | 210.9 | 0 |
| Priority Recommendations | 262.8 | 264.1 | 0 |
| Schedule Recommendations | 214.8 | 228.8 | 0 |
| Weekly Calendar | 284.6 | 319.3 | 0 |
| Reminder Centre | 204.2 | 233.6 | 0 |
| AI Chatbot | 175.6 | 178.9 | 0 |
| Productivity Insights | 241.3 | 242.7 | 0 |
| Evaluation Centre | 168.6 | 176.1 | 0 |
| Fixed Schedule | 166.4 | 246.2 | 0 |
| Preferences & Privacy | 197.0 | 205.3 | 0 |
