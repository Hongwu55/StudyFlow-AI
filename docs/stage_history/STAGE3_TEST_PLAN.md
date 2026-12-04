# Stage 3 technical test plan

## Test scope

**Stage 1/2 regression:** original 50 tests for task CRUD, event conflicts, preferences, priority scoring and explanations.

**Stage 3:** Python test cases in `tests/test_scheduling.py` and `tests/test_scheduling_migration.py`, covering:

| Requirement | Representative test scenario | Expected result |
|---|---|---|
| FR4, recommendation | Priority-ranked tasks and same-day availability | High-priority task receives early legal slot |
| FR4, constraints | Lecture 09:00–12:00 | No block overlaps lecture |
| FR4, preferences | Study window 09:00–17:00, 30-min breaks | Only in-window, break-separated blocks |
| FR4, duration | 125-min task with 60-min maximum blocks | 60, 60 and 5-minute allocations |
| FR4, deadline | Insufficient time before deadline | Partial plan and unallocated minutes |
| FR4, overdue | Deadline already passed | No recommendation; reason displayed |
| FR4, persistence | Accept generated plan and regenerate | Accepted sessions remain; not duplicated |
| FR4, editing | Move saved block to a valid new slot | Updated block persists |
| FR4, consistency | Add fixed lecture over accepted block | Event insertion rejected |
| FR4, atomicity | Submit two conflicting proposed blocks | Nothing saved |
| FR1/FR4 integration | Complete/delete task with planned blocks | Future plans canceled / cascade removed |
| FR1/FR4 integration | Change task deadline or duration after planning | Invalidating edit refused |
| Migration | Existing Stage 2 database with tasks | Existing records preserved; `study_blocks` table added |
| Input validation | Bad horizon, invalid block time, stale preview | Request rejected with error |

## How to run

```powershell
python -m pytest -q
python demo_schedule.py
python benchmark_schedule.py
```

**Build-environment result:** `78 passed` (50 retained + 28 new). Exact benchmark times are machine-specific; **Streamlit browser interaction remains unverified** until tested in the user's environment.

## Manual UI checklist to complete locally

1. Open `http://localhost:8501` and navigate to **Schedule Recommendations**.
2. Generate a 7-day plan with sample tasks and a fixed lecture.
3. Check dates, priorities and break-separated sessions on screen.
4. Uncheck one recommendation and save only the selected blocks.
5. Edit a proposed start/end, then verify that invalid edits are rejected.
6. Verify saved blocks on the Dashboard and under Saved study sessions.
7. Move a saved block successfully; attempt an overlapping move and observe rejection.
8. Delete a block and regenerate to confirm the time can be reused.
9. Restart the app and confirm accepted blocks persist.
10. Record screenshots and actual pass/fail results. Do not mark a manual test passed until reproduced.
