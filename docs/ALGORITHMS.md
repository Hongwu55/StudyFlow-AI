# Algorithms of the intelligent features

## 1. Task prioritisation (FR2) — `src/priority_service.py`
Each open task receives five factors on a 0–100 scale:

| Factor | Definition | Weight |
|---|---|---|
| Urgency U | 100 if ≤ 24 h to deadline (or overdue); 100→90 at 48 h; 90→80 at 72 h; 80→35 at 7 days; 35→0 at 30 days (piece-wise linear) | 0.55 |
| Importance I | (importance − 1) / 4 × 100 | 0.25 |
| Workload W | other open tasks due within ±48 h, capped at 5, × 20 | 0.12 |
| Difficulty D | (difficulty − 1) / 4 × 100 | 0.08 |
| Time T | (minutes − 15) / (1440 − 15) × 100 (small penalty) | −0.02 |

`score = clamp(0.55U + 0.25I + 0.12W + 0.08D − 0.02T, 0, 100)`; High ≥ 55, Medium ≥ 30, otherwise Low.
Ties: earlier deadline, then lower id. Completed tasks are listed last and never recommended. The UI shows each
factor's contribution. Workload is counted with binary search over sorted deadlines, so ranking is O(n log n).

## 2. Personalised schedule recommendation (FR4) — `src/scheduling_service.py`
Inputs: open tasks with remaining minutes (estimate minus future saved sessions), fixed events, saved sessions,
study window, break length, gap around fixed events (version 1.9, default 15 min), horizon (1–14 days), maximum
block length (15–240 min), current time.

```
order tasks:  priority → by score;  deadline (EDF) → by deadline, score;  auto → run both
for each task in order:
    while minutes remain:
        slot ← earliest start on the 15-minute grid (from now, within study hours, before deadline and horizon)
               that is not inside a fixed event or within <gap> minutes of one (before or after),
               nor within <break> minutes of another session
        length ← min(max block, remaining, free time until the next busy interval) rounded to 15 min
        if no slot: record task as unscheduled with the reason; stop
auto: keep the priority plan unless EDF leaves strictly fewer minutes unscheduled
```
Busy time (events widened by the gap, sessions widened by the break) is merged into sorted disjoint intervals; the search jumps over
busy intervals using binary search. Every saved block is re-validated in one transaction (all-or-nothing).
Version 1.10: each planned block (shown as an *academic task*) is labelled by `activity_of`: Assignment and Project
tasks are **Do assignment** unless the title says revision ("quiz revision", "study for"), Exam and Study tasks are
**Study / revise**, and Personal and Other tasks are read from the title (study words, work words, else **Other task**).

## 3. Adaptive reminders (FR3) — `src/reminder_service.py`
* Deadline lead times by priority: High 1440/180/30 min; Medium 180/30; Low 30. Session reminder: 5/15/30/60 min
  before a saved session (preference, default 15).
* Adaptation from behaviour: ≥ 2 snoozes for a task → its final reminder moves from 30 to 60 min; ≥ 2 dismissals →
  the earliest non-essential reminder is dropped.
* Catch-up: if all lead times have already passed when a task is added, one immediate reminder is created.
* Quiet hours (default 22:00–08:00) hide due reminders; disabled reminders show nothing.
* Synchronisation is idempotent (SHA-256 event keys); edits cancel and re-target stale reminders; completed or
  deleted tasks cancel theirs. Snoozes (5/15/30/60) cannot pass the event time.

## 4. Chatbot (FR5) — `src/chatbot_service.py`
1. **Change commands (deterministic, confirmed):** `Mark task #id complete`, `Complete task #id`, `Reopen task #id`;
   `Add|Create|Record [task|assignment|exam|quiz|project|reading|homework] <title> due <when> [, 2 hours, important,
   hard]`. The date parser understands today/tonight/tomorrow/day after tomorrow, in N days/weeks, next week, weekday
   names, ISO dates, D/M[/Y], "15 Dec", "Dec 15" and times such as 5pm, 5:30 pm, 17:00, noon, midnight. Missing or past
   dates produce a clarification; duplicates are refused; nothing is saved before confirmation.
2. **Intent recognition (offline):** ordered rules for schedule suggestion, free time, today's plan, priority,
   reminders, preferences, sessions, overview and help; then task look-up (#id or ≥ 60% title-word overlap); then
   deadlines; otherwise a fallback that explains what is supported.
3. **Grounded answers:** each intent formats facts from a snapshot of the database (ranked tasks, free minutes per
   day, a 7-day schedule preview, sessions, reminders, preferences); schedule previews are never saved.
4. **Live LLM (optional):** two system messages (rules + redacted JSON snapshot marked as data), up to six recent
   messages and the question are sent to an OpenAI-compatible endpoint (HTTPS, or HTTP for localhost only). Failures
   fall back to the offline answer. E-mail addresses and long digit sequences are masked; descriptions are excluded.
