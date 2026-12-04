# Stage 4 — Verification and Manual UI Testing

## Automated testing

Run `python -m pytest -q` from the project root. The Stage 4 suite includes all existing Stage 1–3 tests and new reminder tests. Record the current result in `docs/evidence/stage4_test_results.txt`. Automated tests exercise Python/database behaviour, **not** a browser-driven Streamlit session.

| Area | Evidence to inspect |
|---|---|
| Migration/persistence | Prior tasks and study blocks remain; new reminder tables are added automatically |
| Scheduled reminders | High/medium/low timing, upcoming task and study session alerts |
| Catch-up/no duplicates | Late-created tasks receive at most one immediate catch-up reminder; repeated sync inserts no duplicates |
| Quiet hours | Hidden when disabled/quiet; available again when time and relevance allow |
| User actions | Acknowledge, dismiss, snooze persistence and invalid snoozes rejected |
| Adaptive behaviour | 2+ snoozes move final lead earlier; 2+ dismissals suppress one early lead |
| Integration | Completing/deleting/editing tasks, deleting/moving study sessions cancels obsolete alerts |
| Legacy regression | All previous Stage 1/2/3 tests remain passing |

## Local browser checklist (must be performed on your Windows laptop)

1. Launch Streamlit, verify **Reminder Centre** appears in the sidebar.
2. In Study Preferences, choose quiet hours **00:00–00:00** for demo only (equal times disable quiet hours), enable reminders, and save.
3. Create an unfinished task with a deadline **10 minutes from the current MYT time**. Open the Reminder Centre: expect an immediate catch-up deadline reminder. (If the input time is already past, edit it forward.)
4. Click **Snooze 5 minutes**. The due alert should disappear and its upcoming time change. Use **Check for reminders now** after five minutes. Acknowledge or dismiss it.
5. Verify the History includes the response and number of snoozes; revisit after restarting to verify persistence.
6. Create a longer-deadline task and save a study session. Verify the session alert is created with the configured lead time. For a quick session demo, create a session around 10–20 minutes from now within valid study hours; consider the 15-minute earliest-slot rule in Stage 3.
7. Change a task deadline; observe that obsolete pending reminders are cancelled and new ones are scheduled (or use a 10-minute deadline for an immediate alert).
8. Mark a task **Completed** and check that its pending deadline reminders are cancelled.
9. Change quiet hours so the current clock time is inside the quiet window; due reminders should be hidden. Restore the setting afterward.
10. Run automated tests and `python demo_reminders.py`; screenshot both results.

**Capture:** Dashboard reminder panel, Reminder Centre due and upcoming panels, settings, history, a cancelled reminder after edit/completion, and the Pytest terminal output. Screenshots must reflect your actual local run, not synthetic examples presented as user results.

## Minimum supervisor demo (5–7 minutes)

- Show retained Stage 1 task list and Stage 2 priority.
- Show a saved Stage 3 study session.
- Configure Stage 4 reminder preferences and create a near-deadline task.
- Demonstrate a due reminder, snooze and acknowledgment.
- Show persistence and cancellation after a task update.
- Explain the in-app-only limitation and present automated test results.
