# Stage 4 — Adaptive Reminder Algorithm

## Purpose and relation to the Capstone objectives

Stage 4 implements the **adaptive-reminders** part of RO2. It retains the prior Stage 1 task management, Stage 2 priority scoring and Stage 3 schedule-recommendation features. It uses a **transparent, deterministic reminder policy**, not a newly trained machine-learning model. The LLM chatbot is Stage 5.

## Input data

- Saved unfinished tasks and their current Stage 2 priority (High/Medium/Low).
- Task deadline, importance, difficulty and status.
- Saved Stage 3 study blocks, including their start/end times.
- Configurable reminder enablement, quiet hours and study-session reminder lead.
- Previous reminder actions: acknowledged, dismissed, and number of snoozes.
- Current local date/time, interpreted in **Asia/Kuala_Lumpur (MYT)**.

## Reminder generation

Default deadline lead times, minutes **before the deadline**:

| Priority | Reminder lead times |
|---|---|
| High | 1440, 180, 30 |
| Medium | 180, 30 |
| Low | 30 |

For a saved study session, create a reminder 5, 15, 30 or 60 minutes before its start (user preference, default 15).

**Behaviour adaptation:** If the student has snoozed reminders for the same task twice or more, change its *final* deadline reminder lead from 30 to 60 minutes in later reminder generations. If the student has dismissed reminders for the same task twice or more, suppress one non-essential **early** deadline reminder, keeping the closest reminder. These are simple transparent heuristics, not empirically optimized rules. These adaptations apply to newly generated events; actions already taken are not reversed.

**Late creation:** If all configured trigger points for an upcoming task/session have passed **and no prior reminder exists for that target**, create one immediate catch-up reminder. It has a stable event key so repeated app refreshes never generate duplicates.

**Quiet hours:** The app hides due alerts during the user's quiet window (default 22:00–08:00). An alert is not marked as dismissed merely because of quiet hours. Unhandled deadline alerts remain eligible for display until 24 hours after the deadline; session alerts are relevant only near the session start and are cancelled after the session end. Quiet hours prevent display; they do not run an offline delivery process.

## Lifecycle and audit

1. On Streamlit app load/rerun or manual refresh, `sync_reminders()` collects current tasks, blocks, settings and history.
2. An SHA-256 event key derived from event type + source ID + target time + lead prevents duplicate insertion. This is an idempotency key, not cryptographic authentication.
3. Active notifications are cancelled if their task is completed/deleted, their deadline changes, their study block is removed/rescheduled, or the alert becomes obsolete.
4. Due alerts are displayed in the Reminder Centre, except during quiet hours or when disabled.
5. The user may **Acknowledge**, **Dismiss** or **Snooze** a due reminder. Snoozing supports 5/15/30/60 minutes and cannot run beyond the event target.
6. The database preserves an audit of decisions and snooze counts (including cancelled reminders). Deleted task IDs may be set to NULL, while a task-title snapshot remains in history; do not store sensitive task titles in a publicly accessible database.

Reminder states: `Pending` → `Snoozed` → (`Snoozed` / `Acknowledged` / `Dismissed`); `Pending` → `Acknowledged` / `Dismissed` / `Cancelled`; `Snoozed` → `Cancelled` if the source changes. Previously acted-on reminders are never reactivated by syncing.

## Implementation structure

- `src/storage.py`: idempotent migration creating `reminder_settings`, `reminders` and indexes.
- `src/reminder_service.py`: pure timing/quiet-hour helpers plus transactional sync, retrieval and action APIs.
- `app.py`: Reminder Centre; dashboard due summary; Study Preferences form.
- `tests/test_reminders.py`: deterministic unit, lifecycle, integration and schema migration coverage.
- `demo_reminders.py`: independent synthetic demonstration, no student data affected.
- `benchmark_reminders.py`: simple reproducible CPU-only timing experiment.

## Limitations and risks

- **In-app only:** Streamlit code runs when the application launches, reruns or a user explicitly refreshes. It does not execute periodic jobs when the browser and app are closed. There is **no background service, push, email, SMS or guaranteed precise notification delivery**.
- Default weights, lead times and adaptation thresholds are initial engineering assumptions requiring usability evaluation (RO3).
- Current version targets one trusted local user and lacks authentication. Do not deploy publicly with personal student information.
- The app retains task titles in reminder history for explainability. Remove any sensitive trial data before sharing demos or screenshots.
- A reminder indicates a suggested action; it does not prove a student followed the suggestion or improved productivity.
