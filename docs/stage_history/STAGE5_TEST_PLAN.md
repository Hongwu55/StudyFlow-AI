# Stage 5 — Verification Plan

## Developer automated testing

Run `python -m pytest -q` in the project folder. It covers Stage 1–4 regression
plus Stage 5 snapshot minimality, intent recognition, no-write-before-confirm,
consent, API payload formatting, safe error handling, user history filtering,
read-only responses and compatibility with existing SQLite schema.

Use `python demo_chatbot.py` for a repeatable synthetic offline demo, and
`python benchmark_chatbot.py` for local performance (not live LLM latency).

## Manual Streamlit checklist (run locally on Windows)

| ID | Procedure | Expected result |
|---|---|---|
| CUI-01 | Launch app and open AI Chatbot | Page opens without errors; old pages remain available |
| CUI-02 | Leave API key empty and ask about next week's deadlines | Clearly labeled offline factual preview |
| CUI-03 | Ask for priority ranking | Stage 2 values and task IDs are shown in offline mode |
| CUI-04 | Enter `Mark task #1 complete` (use an existing open task) | Confirmation appears; task remains incomplete |
| CUI-05 | Click Cancel | Task remains unchanged |
| CUI-06 | Repeat request and click Confirm | Task is completed and disappears from active priority list |
| CUI-07 | Provide a valid API key, tick consent, ask a task question | Live LLM result if provider account/network is working |
| CUI-08 | Untick consent, ask again | No remote call; clear offline preview label |
| CUI-09 | Enter invalid key with consent | Safe error, no exposed credentials |
| CUI-10 | Clear conversation | Current session's visible messages cleared |
| CUI-11 | Restart app with existing Stage 4 DB | Tasks, study sessions, reminder records unchanged |

Record actual screenshots and report *actual results* (Pass/Fail, errors,
model and date). Do not mark browser tests as passing before running them.

## Results-reporting metrics

1. Intent/read-only query accuracy = factual responses correct / scenarios tested.
2. Relevance rating (1–5): human comparison of model answer vs user's request.
3. API response latency in seconds measured on actual provider access.
4. Action-confirmation success and unauthorized-mutation test outcomes.
5. Functional test pass percentage, with documented failures and limitations.

The supplied automated tests do not prove user productivity improvement.
