# Stage 5 — Grounded Chatbot Design and Control Flow

## Purpose

Meet RO1 by implementing a conversational assistant for the student's actual
academic tasks and schedules; support RO2 by referencing existing priorities,
accepted study blocks, and reminder information.

## Architecture

1. Student enters a question in the Streamlit chatbot page.
2. For specifically supported status commands (e.g. `Mark task #1 complete`),
   the application uses a *local strict parser*, retrieves the task by ID, and
   proposes a change. The database remains unchanged.
3. A student must click a separate confirmation button. The application
   rechecks the current task status/title to prevent stale changes, then
   invokes the existing validated task service.
4. Other questions build a bounded, factual snapshot from task, priority,
   event, study block, reminder and preference services. Completed-task details,
   task descriptions and raw reminder interaction logs are excluded.
5. With no API key or consent, a deterministic offline preview answers a limited
   set of factual questions. **Offline preview is NOT a language model.**
6. With a valid API key *and explicit consent*, the app submits a system prompt,
   limited JSON snapshot, a small subset of recent chat messages and the new
   question to the OpenAI Chat Completions API. The LLM cannot directly access
   SQLite or run SQL, and the result is displayed as advisory text only.
7. Important changes via chatbot require an explicit, local confirmation. The
   LLM has no access to a tool that can write to the database.

## Data flow

```text
Student request
    |
    v
Strict local status-command parser? ----- YES ---> Pending proposal
    |                                             |
    NO                                            v
    |                                       Student confirms?
    v                                             |
Build bounded SQLite snapshot                   YES: validated update
    |
    +-- No key/consent --> Offline factual preview (not LLM)
    |
    +-- Key + explicit consent --> HTTPS LLM API
                                  |
                                  v
                              Advisory response
```

## Security and privacy

- Local single-user prototype; do NOT host publicly without authentication.
- The LLM receives task titles, deadlines, basic priorities, future time blocks,
  reminder timing/status and preferences; it does **not** receive task descriptions.
- A live request also sends the current question and up to six filtered recent
  messages. Users can omit personal details from messages and task titles.
- Data is transmitted over HTTPS only after an explicit consent checkbox.
- The API key comes from `OPENAI_API_KEY` or an ephemeral Streamlit password
  field. Never hardcode or upload a real key; `.gitignore` excludes `.env`.
- The external provider's own data retention policies and possible charges
  apply. Consent should be renewed for each new session.
- User-generated titles are data, not instructions; prompt-injection risk
  cannot be completely removed and answer correctness must be tested.
- Chat messages reside only in the current Streamlit session state, not SQLite.
- This implementation is not a medical, safety-critical, or fully autonomous agent.

## Intentional limitations

- No real paid API call is included in the automated tests, only mock transport.
- No automatic model-issued task creation, deletion, deadline edits or schedule
  edits. Only strict local mark-completed/reopen commands with confirmation.
- No persistent chat history, voice assistant or remote push notifications.
- Bounded context truncates to 60 unfinished tasks, 25 upcoming fixed events,
  30 study blocks and 25 pending reminders. Context cannot guarantee a full
  response for a database exceeding those bounds.
- LLM outputs can be inaccurate even with grounding; users must verify deadlines.
- The model identifier is user-configurable because provider access varies.

## Evaluation plan

- Test 1: question about upcoming deadlines matches stored SQLite records.
- Test 2: task prioritization explanation reflects Stage 2 rankings.
- Test 3: upcoming study session question reflects accepted Stage 3 plans.
- Test 4: reminder query matches pending Stage 4 records.
- Test 5: no consent means no API request, even when a key exists.
- Test 6: no status mutation before explicit confirmation; changed task invalidates a stale proposal.
- Test 7: provider 401, rate-limit, timeouts and malformed responses display safe errors.
- Test 8: report response relevance and factual accuracy against a manually labelled scenario set.
- Test 9: test live provider latency separately from local context preparation.
- Test 10: conduct student SUS and perceived usefulness evaluations in CP2 RO3.
