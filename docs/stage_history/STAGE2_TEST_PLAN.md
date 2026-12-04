# Stage 2 — testing and evaluation plan

## Tested now: automated backend verification

Use `python -m pytest -q` in the project root. Backend tests exercise the persistent Stage 1 data services and the new priority scoring logic. The regression suite contains **50 tests**: the previous 22 Stage 1 tests plus 28 new tests in `tests/test_priority.py`.

| Test focus | Expected behavior | Evidence |
|---|---|---|
| Deadline urgency | Closer deadlines have equal or greater urgency under equivalent factors | Parametrized tests, reference points |
| Importance and difficulty | Increasing either input raises its factor contribution, all else equal | Unit tests |
| Duration fairness | Maximum long-task penalty is at most 2 points | Unit test |
| Deadline congestion | Other incomplete tasks due within ±48h increase congestion | Unit tests |
| Completed tasks | Completed entries are not recommended or counted as competing deadlines | Unit tests |
| Ranking and explanations | Scores 0–100, deterministic, sorted, interpretable | Unit tests |
| Input handling | Out-of-range values and timezone-aware references rejected | Unit tests |
| SQLite integration | Deadline edit changes ranking; completing task removes it from active ranking | Integration test |
| Compatibility | Stage 1 SQLite task schema can be read without migration | Integration test |

## To test manually on your Windows PC (Streamlit browser)

Use an existing or empty Stage 1 database (back it up first). For reproducible demonstration, use **Load sample demo records** only when both tasks and events are empty.

| ID | Test action | Expected result |
|---|---|---|
| UI-01 | Open Dashboard after adding tasks | Shows ranked active priorities and the top recommendation |
| UI-02 | Open Priority Recommendations | Ranked task table and priority category counters appear |
| UI-03 | Select a task | Reason and five-factor weighted score breakdown displayed |
| UI-04 | Increase importance (save changes) | Recalculated score increases, other factors equal |
| UI-05 | Move a deadline much earlier | Deadline urgency and score increase |
| UI-06 | Add task due near another task | Both tasks' deadline-congestion counts can change |
| UI-07 | Mark top task Completed | It disappears from active recommendations, remains visible as Completed in Task Management |
| UI-08 | Restart Streamlit | Original task data persists; rankings are recalculated |
| UI-09 | Open Schedule and Study Preferences | Stage 1 functions still work |

Capture actual screenshots, browser output and any defects for the CP2 logbook. Do **not** claim UI-01 to UI-09 passed until you run them locally.

## Suggested later validation with users

Have student participants judge representative task-ranking scenarios and compare priority categories/rankings with the model's suggestions. Report **agreement rate**, user-reported usefulness, and examples where expectations differ. User testing is planned for later CP2 and is not part of the 50 backend tests.

## Performance

Run `python benchmark_priority.py`. It generates 10, 100 and 500 synthetic tasks with a fixed random seed, measures wall-clock ranking times locally, and reports the median of seven runs. Measurements vary by hardware and are not universal performance guarantees. If scaling is needed, optimize repeated deadline-window comparisons in the future.
