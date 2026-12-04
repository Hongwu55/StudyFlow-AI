# Architecture

```
┌─────────────────────────── Presentation layer (app.py, Streamlit) ───────────────────────────┐
│ Dashboard · Tasks · Priorities · Schedule · Weekly calendar · Reminders · Chatbot ·           │
│ Insights · Evaluation centre · Fixed schedule · Preferences & privacy   (+ passcode gate)     │
└───────────────┬──────────────────────────────────────────────────────────────────────────────┘
                │ plain Python calls (no business rules in the UI)
┌───────────────▼────────────────────── Service layer (src/) ───────────────────────────────────┐
│ Core: task_service (FR1) · event_service · preference_service · data_service · security        │
│ Intelligent modules: priority_service (FR2) → scheduling_service (FR4) → reminder_service (FR3)│
│                      chatbot_service (FR5: offline NLU + optional LLM client)                  │
│ Views & evaluation:  calendar_service (FR6) · insights_service · evaluation_service            │
└───────────────┬───────────────────────────────────────────────────────┬──────────────────────┘
                │ parameterised SQL (storage.db_connection)              │ HTTPS, only with consent
┌───────────────▼──────────── Data layer (SQLite, one local file) ──┐   ┌▼──────────────────────────┐
│ tasks · fixed_events · preferences · study_blocks · reminders ·  │   │ OpenAI-compatible Chat     │
│ reminder_settings · activity_log                                 │   │ Completions API (optional) │
└──────────────────────────────────────────────────────────────────┘   └────────────────────────────┘
```

## Data model
| Table | Key columns | Notes |
|---|---|---|
| tasks | id, title, description, category, deadline, estimated_minutes, importance, difficulty, status, created_at, updated_at, completed_at | CHECK constraints on ranges and status |
| fixed_events | id, title, event_type, start_at, end_at | classes/exams/commitments; overlaps refused |
| preferences | study_start, study_end, break_minutes | single row |
| study_blocks | id, task_id → tasks (cascade), start_at, end_at, created_at | accepted plan sessions |
| reminder_settings | enabled, quiet_start, quiet_end, study_lead_minutes | single row |
| reminders | event_key (unique), task_id, study_block_id, kind, target_at, scheduled_at, lead_minutes, priority_level, explanation, status, snooze_count | idempotent, auditable |
| activity_log | event_type, task_id, detail (JSON), occurred_at | interaction data for effectiveness indicators |

Times: local Malaysian time (Asia/Kuala_Lumpur) as naive ISO strings for user data; UTC stamps for audit columns.

## Integration of the AI features
1. **Priority → Scheduler:** the planner orders tasks by the explainable priority score (or by deadline, or auto).
2. **Priority → Reminders:** the priority level selects the reminder lead times; changes re-target reminders.
3. **Scheduler → Reminders:** each saved study session receives a session reminder.
4. **All → Chatbot:** the chatbot builds a bounded snapshot (ranked tasks, events, sessions, reminders, free time,
   preferences, a schedule preview) and answers from it; confirmed chatbot actions call the same task service.
5. **All → Calendar / Insights / Audit:** read-only views over the same tables and the activity log.

## Chatbot request flow
```
question ─► status-command parser ─(match)─► proposal ─► student confirms ─► task_service
        └─► task-creation parser ─(match)─► proposal / clarification
        └─► snapshot ─► consent + key/local endpoint? ─ yes ─► redact ─► LLM API ─► answer
                                                 └─ no / failure ─► offline intent rules ─► answer
        (every answer is logged with mode, intent and response time; text is not stored)
```
