# Performance benchmark

Environment: python 3.15.1, platform Windows-11-10.0.26300-SP0, processor Intel64 Family 6 Model 186 Stepping 2, GenuineIntel, sqlite 3.53.4, streamlit 1.68.0, pandas 3.1.2, altair 6.3.0, pytest 9.2.0

| tasks | blocks_planned | allocation_pct | priority_ms_median | schedule_ms_median | db_list_tasks_ms_median | chat_priority_ms_median | chat_plan_ms_median | reminder_sync_ms | audit_ms_median |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 16 | 100.0 | 0.292 | 1.167 | 3.792 | 17.868 | 31.171 | 11.42 | 23.447 |
| 30 | 52 | 100.0 | 0.824 | 6.823 | 3.772 | 23.548 | 42.118 | 19.85 | 29.299 |
| 60 | 64 | 69.9 | 1.629 | 12.103 | 4.582 | 24.758 | 42.761 | 26.71 | 36.836 |
| 120 | 62 | 33.7 | 3.598 | 25.08 | 5.103 | 25.143 | 55.083 | 37.45 | 35.312 |
| 500 | 65 | 8.0 | 12.557 | 74.621 | 8.469 | 35.635 | 115.828 | 121.04 | 61.93 |
| 1000 | 64 | 3.9 | 33.477 | 182.701 | 17.877 | 68.077 | 210.268 | 212.03 | 93.442 |

UI: first script run 1064.2 ms (cold, includes imports).

| page | median_ms | max_ms | errors |
|---|---|---|---|
| Dashboard | 172.9 | 178.7 | 0 |
| Task Management | 152.2 | 161.3 | 0 |
| Priority Recommendations | 218.0 | 219.8 | 0 |
| Schedule Recommendations | 148.7 | 153.3 | 0 |
| Weekly Calendar | 243.4 | 246.7 | 0 |
| Reminder Centre | 155.1 | 158.6 | 0 |
| AI Chatbot | 148.8 | 237.7 | 0 |
| Productivity Insights | 229.1 | 236.6 | 0 |
| Evaluation Centre | 151.8 | 197.8 | 0 |
| Fixed Schedule | 155.2 | 184.8 | 0 |
| Preferences & Privacy | 159.5 | 164.3 | 0 |
