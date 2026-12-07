# Training a StudyFlow-specific language model for the AI Chatbot

> **Update (6 December 2026):** the training kit is now built. It is in [`training/`](../training/README.md)
> (step-by-step guide for Sunway HPC, Malaysian-style training data, Slurm scripts, evaluation and ONNX export).
> It uses a finer label set than this file: 23 intents and 6 slot types, listed in `src/nlu_labels.py`.
> Where the two differ, follow `training/README.md`.

This guide says what to prepare and what to do to replace the chatbot's fixed rules with a trained model that
understands natural language and is tied to StudyFlow AI's features. Everything listed under "you" needs your
decision, your accounts or real people. The coding steps can be done together in this repository.

---

## 1. Why the current chatbot feels fixed

The offline chatbot (`src/chatbot_service.py`) decides what a message means with **regular-expression rules**
(`INTENT_RULES`, `classify_intent`) and hand-written parsers for dates, durations and task names
(`parse_due`, `propose_create_action`, `propose_move_action`, …). That has two consequences:

- A message is only understood if it contains the expected keywords. "Is my calendar packed on Thursday?" or "got
  anything due soon ah?" can miss every rule and get the fallback answer.
- Every new phrasing needs a new rule, and rules start to clash. For example, `(?<!how )busy` exists only to keep
  "How busy am I this week?" away from the `classes` rule.

The **answers** themselves are accurate, because they are computed from the student's own database: the ranking,
the free slots and the 7-day plan. What goes wrong is **understanding the question**. So the model should be trained
to understand the message. It should not be trained to make up answers.

## 2. What to build (decision)

| Option | What it is | Verdict |
|---|---|---|
| Train a language model from scratch | Billions of words, many GPUs, weeks | Not possible for a capstone. Do not do this. |
| **A. Fine-tune a small understanding model (recommended)** | A pre-trained encoder (MiniLM / DistilBERT, 20–70 M parameters) learns StudyFlow's intents and details from your examples. The app keeps computing every answer from the database. | Trains in minutes on a laptop or free Colab. Runs on the CPU with under 300 MB of memory, so it fits the free Streamlit hosting. Easy to measure and explain in the report. |
| B. Fine-tune a small chat LLM (optional extension) | Qwen2.5-1.5B/3B-Instruct or Llama-3.2-1B/3B, fine-tuned with LoRA to turn a message into a JSON "tool call" and to word replies naturally | Needs a GPU to train (free Colab T4 is enough) and cannot run on free Streamlit hosting. It can run on your laptop with Ollama, which the app's live LLM mode already supports (`http://localhost:11434/v1`). Harder to evaluate. |

**Recommendation:** do Option A first. It fixes the real problem, works on the public website and gives clear
numbers for the report (intent accuracy and detail F1 before and after). Treat Option B as future work, or as a
demo on your laptop if time allows.

The model's job in both options:

```
student message ──► trained model ──► {intent, details, confidence}
                                         │
                       confidence < 0.6 ─┼─► ask a short clarifying question (or use the old rules)
                                         ▼
                 existing StudyFlow code computes the answer from the database
                 (changes: shown as a proposal and done only after the student confirms)
```

The model **never** writes to the database and never sees other students' data. Each change still goes through the
existing confirmation step (`confirm_action`).

## 3. The label set: what the model must understand

This is the contract between the model and the app. Write it down before collecting any data, and do not change
it during training. Store it as `docs/chatbot_labels.md`.

### 3.1 Intents that change data (always confirmed)

| Intent | Example messages | App code that runs it |
|---|---|---|
| `create_task` | "add stats quiz revision due thursday 8pm, 1h", "I need to submit the marketing report next Friday 5pm" | `propose_create_action` → `confirm_action` |
| `update_deadline` | "move the lab report to Monday noon", "push #4 back by two days" | `propose_move_action` |
| `set_status` | "I finished the lab report", "mark #3 done", "actually I haven't started #2" | `propose_status_action`, `propose_done_by_name` |
| `save_blocks` | "ok save that plan", "yes put those study blocks in" | `save_offer` / `confirm_action` |
| `new_commitment` | "I have a quiz on Friday", "there's a group meeting tomorrow 3–5" | `propose_from_statement` |

New abilities, such as adding a fixed class, deleting a task, snoozing a reminder or changing study hours, need
new app code as well as new labels. Decide now whether they are in scope. If they are, add them to this table.

### 3.2 Intents that ask a question (answered from the database)

`deadlines`, `task_lookup`, `priority`, `schedule_suggestion`, `today_plan`, `classes`, `free_time`,
`feasibility`, `workload`, `cannot_finish`, `reminders`, `preferences`, `sessions`, `overview`, `help`,
and `out_of_scope`, which replaces `fallback` (for example "what's the weather", "write my essay for me").

The answer functions already exist for every one of these (`offline_answer`).

### 3.3 Details ("slots") the model marks inside the message

| Slot | Example (marked part in brackets) |
|---|---|
| `TASK` | "add [stats quiz revision] due thursday" |
| `TASK_REF` | "move [#4] to monday" |
| `WHEN` | "due [next Friday 5pm]", "what's on [tomorrow]", "[this week]" |
| `DURATION` | "[1h 30m]", "[about two hours]" |
| `IMPORTANCE` | "[very important]", "[importance 4]" |
| `CATEGORY` | "[exam]", "[quiz]", "[assignment]" |
| `STATUS` | "[finished]", "[haven't started]" |

The model only **finds** the text. Turning "next Friday 5pm" into a date stays in the tested code
(`parse_due`). This keeps dates correct and auditable.

## 4. What you need to prepare

### 4.1 Accounts and tools (you)

- [ ] A **Hugging Face** account (free) to download the pre-trained model. A private model repository there is
      optional.
- [ ] **Google Colab** (free) if your laptop is slow. Option A also trains on a normal laptop CPU in minutes.
- [ ] Python packages, in a separate training environment and not in the app's `requirements.txt`:
      `transformers`, `datasets`, `setfit`, `scikit-learn`, `accelerate`, `seqeval`, `onnxruntime`, `optimum`.
      Option B also needs `peft`, `trl` or `unsloth`, and Ollama on your laptop.
- [ ] A labelling tool: a spreadsheet is enough for intents. **Label Studio** (free, local) makes slot marking
      faster.

### 4.2 Data (you collect, we format)

| Set | Size to aim for | Used for |
|---|---|---|
| Intent examples | 80–150 per intent, about 2,500 in total | training and validation |
| Slot-marked examples | about 1,000 (mostly `create_task`, `update_deadline`, `set_status`, `classes`) | training and validation |
| **Real-user test set** | 200 or more messages written by people who never saw the labels | final test only, never trained on |

Where the examples can come from:

1. **You and your classmates**: ask 5–10 students to write how they would ask for each feature, in their own
   words, including short forms ("tmr", "asgmt"), typos and Malaysian English ("got any deadline this week ah").
   Get their consent, and do not collect names or personal details. Check with your supervisor whether this needs
   an ethics amendment.
2. **The user evaluation**: the questions participants typed or wrote in the open answers, only as far as their
   consent covers it. These stay private (`data/` is git-ignored) and go into the **test set**, not the training
   set.
3. **Existing project phrases**: the test files (`tests/test_chatbot.py`, `test_feedback_changes.py`,
   `test_v14_changes.py`) and the help text. Do **not** train on `INTENT_SET` and `CREATE_SET` in
   `evaluation/ai_scenarios.py`: they are the held-out evaluation sets (50 and the task-creation commands).
4. **AI-generated paraphrases** are allowed, but only with three conditions: you read and correct every line, you
   mark them `"source": "synthetic"`, and you state their use in the report's AI-use declaration. Never use them in
   the test set.

Include **negative examples**: out-of-scope questions, greetings, "thanks", and messages that look similar but mean
something else ("I can't find the calendar" is not `cannot_finish`).

### 4.3 Data format

One JSON object per line (`data/nlu/train.jsonl`, `valid.jsonl`, `test_real.jsonl`):

```json
{"text": "got anything due this week ah", "intent": "deadlines", "slots": [{"label": "WHEN", "start": 17, "end": 26}], "source": "classmate"}
{"text": "add stats quiz revision due thu 8pm, 1h", "intent": "create_task", "slots": [{"label": "TASK", "start": 4, "end": 23}, {"label": "WHEN", "start": 28, "end": 35}, {"label": "DURATION", "start": 37, "end": 39}], "source": "self"}
```

Rules: no real names, student IDs or emails. Fictional task titles only. Each sentence appears in only one split,
and near-duplicates ("due fri" / "due friday") stay in the same split.

## 5. Steps (Option A)

| # | Step | Who | Output |
|---|---|---|---|
| 1 | Freeze the label set (section 3) and decide which new abilities are in scope | you | `docs/chatbot_labels.md` |
| 2 | Collect and label the data (section 4.2) | you, classmates | `data/nlu/*.jsonl` |
| 3 | **Baseline:** run the current rule-based chatbot on `test_real.jsonl` and record intent accuracy and detail accuracy | code | the "before" numbers for the report |
| 4 | **Train the intent model** with SetFit on `sentence-transformers/all-MiniLM-L6-v2` (built for small datasets; about 5–15 minutes on a CPU) | code | `models/studyflow-intent/` |
| 5 | **Train the slot model:** token classification (BIO tags) on `distilbert-base-uncased`, 3–5 epochs (about 10 minutes on Colab) | code | `models/studyflow-slots/` |
| 6 | **Evaluate on `test_real.jsonl`:** accuracy, macro-F1, confusion matrix, slot F1 (`seqeval`), speed and model size. Check each mistake. | code + you | the "after" numbers, and an error analysis |
| 7 | **Shrink the models:** export to ONNX and quantise to int8 (each about 25–70 MB) | code | files small enough for GitHub (under 100 MB each) and for the 1 GB Streamlit server |
| 8 | **Connect to the app:** new `src/nlu_model.py` (loads once with `st.cache_resource`) feeds `answer_question`. Below a 0.6 confidence, ask a clarifying question or fall back to the old rules. Keep the confirmation step. | code | the chatbot uses the model |
| 9 | **Tests and evidence:** unit tests for the loader and the fallback; add the model results to `evaluation/ai_scenarios.py` and `run_all`; keep the 50-question `INTENT_SET` as a second, unchanged check | code | updated evidence files |
| 10 | Re-test with a few real users if time allows, and update the report (and the poster when you say so) | you | report section |

**Targets to state in the report:** intent accuracy of at least 90% and slot F1 of at least 85% on the real-user test
set, no drop on the old `INTENT_SET`, and a median answer time under 300 ms on the server.

## 6. Steps (Option B, optional)

1. Turn the labelled data into chat examples. The input is the user message plus a short summary of the student's
   open tasks. The target is a JSON tool call, for example
   `{"tool": "create_task", "title": "...", "when": "thu 8pm", "minutes": 60}`, or a tool call followed by a reply
   written from the tool's result. Aim for 1,500–3,000 examples.
2. Fine-tune `Qwen2.5-1.5B-Instruct` with LoRA (TRL `SFTTrainer` or Unsloth) on Colab's free T4: 2–3 epochs, about
   1 hour.
3. Check that the JSON is valid in at least 98% of the `test_real` cases, and measure tool and argument accuracy.
   Look for invented facts in the replies.
4. Export to GGUF, run it with **Ollama** on your laptop, and set the app's live LLM mode to base URL
   `http://localhost:11434/v1` and your model name. The existing `send_api` already accepts a local endpoint
   without an API key.
5. Limits to state in the report: it runs only where Ollama runs (not on the free public website), it is slower,
   and its free-text replies can still contain mistakes. The app must keep checking every tool call before acting.

## 7. Timeline against your deadlines

Today is 6 December 2026. The poster is due on **11 December**, the report and logbook on **24 December**, and the
SPARK presentation on **7 January 2027**.

| Dates | Work |
|---|---|
| 7–9 Dec | Steps 1–3: labels, data collection (send the classmate form on day 1), baseline |
| 10–12 Dec | Steps 4–7: train, evaluate, shrink |
| 13–16 Dec | Steps 8–9: connect to the app, tests, evidence, deploy and check the live site |
| 17–24 Dec | Report chapters (method, results before and after, limitations); optional small user re-test |
| by 7 Jan | Optional Option B demo for SPARK |

The model will **not be ready before the poster deadline (11 Dec)**. Either describe it on the poster as "in
progress / planned", or keep the poster to the current chatbot. You decide when the app is final and the poster can
be edited.

## 8. Risks and how to handle them

| Risk | Handling |
|---|---|
| Too little real data, so the model only learns your own phrasing | Several writers, a real-user test set, and reporting accuracy on real messages only |
| Synthetic data inflates the scores | Synthetic data only in training, never in testing; declare its use |
| Wrong action carried out | The model only proposes; the student confirms; low confidence means a question, not an action |
| Model too big for the free server | MiniLM/DistilBERT in int8 ONNX; measure memory on the live site |
| Dates read wrongly | Dates still go through `parse_due`, which already has tests |
| Privacy | No personal data in the training files; real-user messages stay private; the model runs on the server, not through an outside API |

## 9. Your checklist before training starts

- [ ] Option chosen (A, or A then B)
- [ ] Label set frozen, and decision on new abilities made
- [ ] Supervisor told; consent and ethics coverage for the classmate examples confirmed
- [ ] Hugging Face account created (and Colab, if needed)
- [ ] About 2,500 intent examples and about 1,000 slot-marked examples collected and checked
- [ ] Real-user test set of 200 or more messages collected separately and not looked at while training
- [ ] AI-generated paraphrases (if any) reviewed, marked as synthetic and noted for the AI-use declaration
