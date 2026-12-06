# Evidence index

Generated 2026-12-06T20:54:22 with `python -m evaluation.run_all`.

* Automated tests: 388/388 passed (151.5 s) — `pytest_report.xml`, `pytest_output.txt`
* AI features — `ai_feature_evaluation.md/.json` (first run before fixes in `run1_before_fixes/`)
* Functional tests — `functional_tests.md/.csv`
* Integration tests — `integration_tests.md/.csv`
* Non-functional tests — `non_functional_tests.md/.csv`
* Performance — `performance_benchmark.md/.json`

| Feature | Scenario cases | Passed | Agreement (%) |
|---|---|---|---|
| Prioritisation | 11 | 11 | 100.0 |
| Scheduling | 7 | 7 | 100.0 |
| Reminders | 12 | 12 | 100.0 |
| Chatbot | 5 | 5 | 100.0 |

| Suite | Pass | Fail | Pending | total |
|---|---|---|---|---|
| FT | 27 | 0 | 0 | 27 |
| IT | 14 | 0 | 0 | 14 |
| NFT | 16 | 1 | 0 | 17 |
