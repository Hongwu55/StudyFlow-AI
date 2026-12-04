# Stage 4 — Supervisor Demonstration Script

**Estimated talk time:** 5–7 minutes plus wait time if showing a live snooze.

**Introduction (30 seconds):** "Stage 4 adds a persistent adaptive reminder mechanism to the previous task management, priority ranking and study scheduling. It covers the adaptive reminder aspect of research objective RO2."

**1. Retained functions (45 seconds):** Open Dashboard, Task Management, Priority Recommendations and saved study sessions. Explain that no old database tables were removed.

**2. Settings (45 seconds):** Open Study Preferences. Show enable/disable, quiet hours and lead time for study sessions. For a daytime/nighttime demo, temporarily set equal quiet-hour start/end to disable suppression.

**3. Dynamic reminder (90 seconds):** Add a task due 10 minutes from now. The reminder engine detects that all standard lead times have passed and generates one immediate catch-up alert. Open Reminder Centre and show its title, status, MYT time and explanation.

**4. Interaction/adaptation (60 seconds):** Choose a 5-minute snooze and show upcoming reminders. Explain that responses are saved and two snoozes can cause the next generated final notice for that task to be scheduled earlier. If the presentation is short, show the deterministic demo script instead of actually waiting five minutes.

**5. Integration (45 seconds):** Show that finishing a task or moving a study session invalidates its old pending alerts. Demonstrate the history and cancellation status.

**6. Validation (45 seconds):** Run `python -m pytest -q` and `python demo_reminders.py`. Explain that backend tests pass, while Streamlit browser interactions must be verified locally.

**Limitations (30 seconds):** "This is an in-app reminder mechanism, not phone push notifications. If the application is closed, background delivery does not occur. Reminder timing and feedback thresholds require further user evaluation in RO3."

**Next stage:** "Stage 5 will integrate a controlled LLM chatbot with the saved tasks, priority recommendations, study schedule and reminder state."
