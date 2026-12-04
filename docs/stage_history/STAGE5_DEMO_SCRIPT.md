# Stage 5 — Supervisor Demonstration (5–7 minutes)

1. **Overview (30 sec):** Stage 5 adds grounded chatbot interaction to Stage 1–4.
   This completes the planned AI feature integration for RO1 and supports RO2.
2. **Existing data (45 sec):** Show Task Management, Priority Recommendations,
   accepted study sessions and Reminder Centre. The chatbot reads these modules.
3. **Offline factual preview (60 sec):** Without a key, open AI Chatbot and ask
   `What is due this week?`, `What should I prioritize?` and `Show my study preferences`.
   Explicitly state **offline preview is not an LLM**.
4. **Safe task action (60 sec):** Ask `Mark task #1 complete` (replace #1 with
   existing task ID), demonstrate that the task remains unchanged until clicking
   Confirm, then verify updated status in Task Management. Repeat with Cancel.
5. **Live LLM (60 sec; requires your own configured key/account):** Supply the
   API key in the password field, tick data-sharing consent, ask for a brief
   personalized plan; verify the model cites actual task data. If credentials
   are unavailable, use the mocked API test in `tests/test_chatbot.py` and
   disclose that live mode was not demonstrated.
6. **Verification (45 sec):** Run `python -m pytest -q` and
   `python demo_chatbot.py`. Discuss consent and no-write-before-confirm tests.
7. **Limitations/next steps (45 sec):** No automatic writes by the LLM;
   external provider may err or be unavailable; chat history is in memory only.
   Full integration/UI testing, objective-linked evaluation, SUS and final
   reporting remain for next development phase.
