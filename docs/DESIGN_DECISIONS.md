# Design decisions, trade-offs and limitations

## Architecture
* **Three layers (Streamlit UI → service layer → SQLite).** Every rule lives in `src/`; `app.py` only collects input and
  displays results. The AI modules can therefore be tested and replaced without the interface (NFR6). A static import
  check (NFT15) confirms that no service module imports Streamlit.
* **SQLite, single user, local.** No server to install, transactional (all-or-nothing saving of a study plan), enough
  for one student. Multi-user deployment would need authentication and a server database (future work, NFR7).
* **Injected clock.** Every state-changing service accepts `now`. The app passes the real Malaysian time; tests pass a
  fixed time. This fixed the Stage 6 "time bomb" in which tests with fixed dates started failing after those dates.
* **Activity log.** A small `activity_log` table records interactions (tasks created/completed, plans generated/saved/
  edited, sessions moved/deleted, chatbot answers with mode and response time, exports). It supplies the
  effectiveness indicators of CP1 Table 5 without storing chat text.

## Intelligent features
* **Explainable scoring rather than a trained model (FR2).** No labelled student data exists to train or validate a
  model, and the CP1 proposal specified a weighted formula. Every score is decomposed into factor contributions shown
  as a chart. Category is deliberately not an input, so no task type is favoured (NFT17).
* **Greedy constraint-based planner with strategy selection (FR4).** Greedy allocation is fast and easy to explain.
  Evaluation showed that priority-first ordering can miss an urgent low-importance deadline when time is scarce,
  so the final **auto** strategy also runs earliest-deadline-first and keeps whichever leaves less work unscheduled.
  On 300 random workloads, auto raised mean allocation from 87.6% to 92.8% with zero constraint violations.
* **Rule-based adaptive reminders (FR3).** Transparent lead times by priority, simple adaptation (two snoozes → final
  reminder 60 min earlier; two dismissals → drop the earliest), quiet hours and catch-up reminders. In-app only.
* **Hybrid chatbot (FR5).** An offline natural-language layer (intent rules, a task-look-up matcher and a date/time
  parser) works without internet, cost or data sharing. A live LLM is optional, OpenAI-compatible (so a local model can
  be used), and needs explicit consent. Every change requested in chat becomes a proposal that the student confirms;
  the model has no write access. Data sent to an LLM is minimised and redacted (no descriptions; e-mails and long
  numbers masked).

## Privacy and security (NFR3, NFR4, CP1 §3.11)
* No identity fields are stored; all data stays on the computer; the server listens on localhost only.
* Optional passcode lock with constant-time comparison and lockout; API keys only in memory or environment variables.
* Students can export all their data (JSON) and permanently erase it (typed confirmation).
* Parameterised SQL everywhere (NFT09 shows injection strings are stored as plain text).

## Changes made after testing (CP2 test → fix → retest)
| Finding (first evaluation run) | Fix | Retest |
|---|---|---|
| Chatbot missed 4 of 50 phrasings (e.g. "Plan for today?", "When am I free to study?") | Added general vocabulary to three intents | 50/50; first-run result kept as evidence |
| "due 10/12 by noon" lost the date (last cue word was used) | Use the right-most cue whose remainder contains a date | 15/15 creation commands |
| Ranking 1,000 tasks took 1.3 s (pairwise O(n²) workload count) | Binary search over sorted deadlines (O(n log n)) | 32 ms; identical results on 3,047 tasks |
| Planning 60 tasks took 2.8 s (timestamps re-parsed at every 15-min step) | Pre-parsed, merged busy timeline with interval jumping | 6 ms; identical plans on 1,200 random cases |
| Server reachable from other devices on the network | `server.address = "localhost"` | NFT08 pass |

## Known limitations
* Reminders are shown only while the app is open; there are no phone or operating-system notifications.
* The planner is heuristic, not globally optimal; tasks are split into blocks of at most the chosen length.
* Priority weights are design values from the proposal, not learned; thresholds may need tuning with real users.
* The offline chatbot understands supported phrasings only; open-ended questions need the optional LLM.
* Productivity effects can only be shown with real participants (SUS and self-reported confidence); synthetic tests
  verify correctness, not learning outcomes.
