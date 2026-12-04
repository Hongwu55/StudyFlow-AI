# Stage 3 scheduling model: design and assumptions

**Connection to CP1:** Stage 3 addresses the Personalized Schedule Recommendation function in RO2/FR4. It consumes the existing Stage 2 priority scores and Stage 1 task, fixed-event and study-preference data. No neural network is trained.

## Processing sequence

1. Read **unfinished tasks** from SQLite, including deadline, estimated duration, importance and difficulty.
2. Rank them using Stage 2's explainable weighted model (higher score first; deadline and task ID break ties).
3. Read previously accepted `study_blocks`, fixed commitments and the student's `study_start`, `study_end` and `break_minutes` preferences.
4. For each task, calculate **outstanding unscheduled minutes** as `estimated_minutes - future accepted study minutes` (bounded below by zero). Past study blocks are history but not verified completed work.
5. Skip tasks with passed deadlines and explain why they cannot be scheduled.
6. Search the earliest legal **15-minute grid** of start times from current local time through the planning horizon (`1–14 days`) or the task deadline, whichever comes first.
7. Reject any period overlapping fixed events, saved/generated study blocks plus configured inter-block break, outside the preferred daily study window, or after the task's deadline.
8. Allocate up to `max_block_minutes` (15–240) per continuous block, splitting longer tasks as necessary. A short final remainder (e.g. 5 minutes) is allowed.
9. Produce a **preview** of ordered study blocks, their task priorities, allocated minutes and unscheduled minutes with explanations.
10. Allow the student to exclude/edit blocks; before saving, perform a **transactional, all-or-nothing validation** against current SQLite records. If constraints changed or a slot became stale, reject with explanation.
11. Accepted blocks are stored in the `study_blocks` table and displayed in the Dashboard. They are not automatically treated as completed work.

## Hard constraints (the code validates these before persistence)

- Study block starts in the future, ends after it starts, uses whole minutes.
- Start/end share a date and fit within the student's defined daily study window.
- End time does not exceed the task deadline.
- No overlap with fixed events or other saved blocks; configurable breaks separate study blocks.
- A task cannot have more *future* accepted minutes than its estimated duration.
- No saving on a missing or completed task.
- New fixed events cannot overlap saved study blocks.
- Changes that would invalidate saved blocks (deadline/estimated duration) are refused until the blocks are edited or removed.
- Completing a task cancels future scheduled study blocks; deleting a task removes them via foreign-key cascade.

## Heuristic and limitations

This is **priority-first, earliest-valid-slot greedy scheduling**. It is transparent, reproducible and low-cost for a single-user prototype but is **not guaranteed to maximize deadline compliance or total allocation globally**. It does not predict the student's ability, infer actual task duration, automatically import university timetables, or account for recurring calendar rules. The planner will display incomplete allocation rather than falsely promising it can fit all tasks. Time is stored as **local naive Asia/Kuala_Lumpur** timestamps; DST and travel timezones are outside this prototype scope.

## Evaluation opportunities

- **Task allocation rate:** accepted or proposed study minutes / minutes requested, across synthetic scenarios; report unallocated minutes.
- **Conflict count:** number of blocked fixed-event and study-session overlaps in accepted output (target 0).
- **Deadline compliance:** saved sessions finishing no later than their task deadlines (target 100%).
- **User acceptance:** proportion of proposed blocks accepted or edited during later usability tests.
- **Performance:** measured generation time under multiple task volumes, with hardware clearly reported.

The synthetic demo `demo_schedule.py` and unit/integration tests provide deterministic evidence. User effectiveness cannot be claimed until subsequent evaluation.
