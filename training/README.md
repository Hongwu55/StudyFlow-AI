# Training the StudyFlow chatbot language model (Sunway HPC)

This folder has everything needed to train a model that **understands** what a Malaysian university student types
to the StudyFlow AI chatbot, including English, Malay, Manglish, short forms and typos. You run it on the Sunway
HPC GPU cluster, or on your own laptop GPU if the HPC is not available.

```
"eh tolong add Accounting quiz due esok 8 malam, susah gila"
        │
        ▼  trained model (this folder)
intent = create_task (100%)    TASK = "Accounting quiz"   WHEN = "esok 8 malam"   DIFFICULTY = "susah gila"
        │
        ▼  existing app code (src/chatbot_service.py): esok 8 malam -> tomorrow 8pm
"Confirm adding task “Accounting quiz” — Exam, due Tue 08 Dec 2026, 08:00 PM, difficulty 5/5?  [Confirm] [Cancel]"
```

The model only reads the message. Every answer is still computed from the student's own data by the app, and every
change still needs the student to press Confirm. So the model cannot make up deadlines or change data on its own.

> **On the Sunway HPC (Open OnDemand: upload instead of git clone), follow [hpc/SUNWAY_HPC_GUIDE.md](hpc/SUNWAY_HPC_GUIDE.md)** step by step. The sections below explain the kit.

---

## 1. What is in this folder

| File | What it does |
|---|---|
| `../src/nlu_labels.py` | The label set: **23 intents** (what the student wants) and **6 slot types** (TASK, TASK_REF, WHEN, DURATION, IMPORTANCE, DIFFICULTY). Shared with the app. |
| `malaysia_lexicon.py` | Malaysian university vocabulary: course names and codes, MPU subjects (TITAS, Hubungan Etnik…), FYP, co-curriculum, Malay date words (esok, lusa, Isnin…Ahad, Disember), times (8 malam, 2359), Manglish particles (lah, ah, leh), short forms (tmr, asgmt, pls). |
| `templates.py` | 7–25 sentence patterns per intent, written in the way students chat. |
| `generate_data.py` | Fills the templates with the vocabulary and adds chat noise. Writes `data/generated/`. |
| `data/challenge_set.tsv` | 107 hand-written test messages with different wording from the templates. |
| `data/real_user_messages_TEMPLATE.csv` | Template for the real-student test set you collect (section 7). |
| `joint_model.py` | The model: pretrained encoder + intent head + slot head. |
| `train.py` | Trains one backbone with one seed; keeps the best epoch on the validation set. |
| `evaluate.py` | Scores a model, or the **current rule-based chatbot** (`--baseline`), on all test sets. |
| `select_best.py` | Compares all runs (mean ± sd over seeds) and picks the model to ship. |
| `export_onnx.py` | Converts the chosen model to ONNX, compresses it to int8 for the free Streamlit server and checks it still gives the same answers (it picks the smallest compression that keeps 97% of answers the same). |
| `predict.py` | Try the model on your own messages. |
| `download_models.py` | Downloads the backbones once (HPC compute nodes may have no internet). |
| `hpc/` | Slurm scripts for Sunway HPC: `config.env` (you fill in), `setup_env.sh`, `submit_all.sh`, job scripts. |
| `release/make_model_release.py` | Packs the exported model as `dist/studyflow-nlu.zip` for a GitHub release and writes the app's download manifest `models/studyflow-nlu.json` (section 8). |
| `../src/nlu_model.py` | Light runtime used by the app: runs the ONNX model with no PyTorch. |
| `../src/nlu_service.py` | Loads (or downloads) the model for the chatbot, falls back to the rules, translates Malay dates (section 8). |
| `../tests/test_training_data.py` | Automated checks of the data, labels, metrics and scripts. |

## 2. The training data and why it suits Malaysian students

There are no real chat logs to train on, so the data is **synthetic**: produced by `generate_data.py` from
developer-written templates and vocabulary. It contains no real people and no personal data. It is designed
around how Malaysian students write:

* **Language mix:** about 25% of messages contain Malay words ("esok ada kuiz", "dah siap", "tak sempat") and about
  21% contain Manglish particles ("can or not ah", "settle liao", "pls lah"). The rest is Malaysian-style English.
* **Study life:** course names from Malaysian programmes (Business, Computing, Engineering, Psychology, Hospitality…),
  course codes like `ACC2133`, MPU subjects, FYP and internship work, tutorials, labs, quizzes, past-year papers,
  study week, co-curriculum, part-time shifts, solat Jumaat.
* **Dates and times as students write them:** esok, lusa, malam ni, Jumaat depan, 15 Disember, 15/12, 2359,
  11.59pm, "8 malam", "pukul 5 petang".
* **Chat noise:** lower case, short forms (tmr, asgmt, b4, dy), openers (eh, bro, alamak), a few typos and emoji.

| Split | Messages | Used for |
|---|---:|---|
| train | 8,280 | learning (360 per intent) |
| valid | 920 | choosing the best epoch and the best model, on **its own unseen templates** (about 1 in 5 of the rest) |
| test | 1,380 | final score on **templates never used in training** (about 1 in 5 templates is held out) |
| challenge | 107 | final score on hand-written messages with different wording |
| real_user | yours | final score on real students' messages (section 7), the only fully honest test |

Run `python -m training.generate_data` to rebuild the data (same seed = same data). `data/generated/SAMPLES.md`
shows examples and `stats.json` the counts. The app's own evaluation questions (`evaluation/ai_scenarios.py`) and
the challenge set are removed from the training data automatically.

**Honesty in the report:** say the training data is synthetic, generated by templates (with AI assistance where
that applies: follow your AI-use declaration), that the test and challenge sets are also synthetic, and that only
the real-user set measures real use. Do not present synthetic results as real-user results.

## 3. What you need to prepare

- [ ] **Sunway HPC account** and how to log in (SSH host name, user name; from the HPC welcome e-mail or guide).
- [ ] From the Sunway HPC guide or support team: the **GPU partition name**, an **account/project code** if they use
      one, the **module names** for Python 3.10–3.12 and CUDA, and whether compute nodes have internet.
- [ ] About **15 GB** of storage in your HPC home or project folder (models + 12 runs).
- [ ] The code on the HPC: `git clone https://github.com/Hongwu55/StudyFlow-AI.git` (commit and push this folder
      first).
- [ ] *(Strongly recommended)* **150 or more real messages** from students, collected with consent (section 7).

No passwords, tokens or keys go into any file here. You type your password only when SSH asks.

## 4. Step by step on Sunway HPC

**Step 1: log in and get the code** (from Windows PowerShell; replace the placeholders with your details):

```powershell
ssh <your-username>@<sunway-hpc-login-host>
```

Then, on the HPC:

```bash
git clone https://github.com/Hongwu55/StudyFlow-AI.git
cd StudyFlow-AI
```

**Step 2: fill in `training/hpc/config.env`** (`nano training/hpc/config.env`). Find the values with:

```bash
sinfo -s                      # partitions: pick the GPU one -> SLURM_PARTITION
module avail python cuda      # module names -> MODULES, e.g. "python/3.11 cuda/12.1"
sacctmgr show assoc user=$USER format=account   # your account code, if any -> SLURM_ACCOUNT
```

Set `TORCH_INDEX_URL` to match the CUDA version (cu118, cu121, cu124 or cu126). If unsure, keep cu121.

**Step 3: one-time setup on the login node** (about 10–20 minutes):

```bash
bash training/hpc/setup_env.sh
```

It creates `training/.venv`, installs PyTorch and the packages, downloads the four backbones into
`training/hf_cache/` and generates the data.

**Step 4: smoke test on a GPU node** (about 5 minutes; checks the GPU and the offline models):

```bash
bash training/hpc/submit_all.sh --smoke
squeue -u $USER                                   # wait until the job disappears
cat training/outputs/logs/studyflow-nlu-smoke-*.out
```

It must end with "Smoke test passed". If not, see section 9.

**Step 5: the full run:**

```bash
bash training/hpc/submit_all.sh
```

This submits 12 training jobs (4 backbones × 3 seeds, at most 4 at a time) and an export job that starts when they
have all ended. Each MiniLM run takes roughly 5–15 minutes on a modern GPU, the base-size models two to three times that,
so expect about 1–2 hours in total, plus queue time.

| Backbone | Size | Why it is a candidate |
|---|---|---|
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 118 M, 118–182 MB int8 | Small, fast, multilingual (English + Malay). Likely the best fit for the free app server. |
| `distilbert/distilbert-base-multilingual-cased` | 135 M, ~140 MB int8 | A second small multilingual option. |
| `mesolitica/malaysian-debertav2-base` | base size | Pretrained on Malaysian text by Mesolitica, so it knows Malay and Manglish. |
| `FacebookAI/xlm-roberta-base` | 278 M, ~280 MB int8 | Too big for the free server. Trained only as an upper bound ("how good could a bigger model be?"). |

**Step 6: collect the results.** When `squeue -u $USER` is empty:

| File (in `training/outputs/`) | What it shows |
|---|---|
| `selection.md` | All backbones compared (mean ± sd over 3 seeds) and the chosen one |
| `export/studyflow-nlu/` | **The model for the app**: `model.onnx`, `tokenizer.json`, `model_config.json` |
| `export/studyflow-nlu/eval/eval_report.md` | Scores of the exported model on test, challenge and real-user sets |
| `baseline/eval_report.md` | Scores of the current rule-based chatbot on the same sets ("before") |
| `runs/<run>/report.md`, `errors_*.jsonl` | Per-run details and the messages each model got wrong |
| `logs/` | Job logs |

Copy them to your laptop (run in PowerShell on your laptop, in the StudyFlow_AI folder):

```powershell
scp -r <your-username>@<sunway-hpc-login-host>:StudyFlow-AI/training/outputs/export training/outputs/
```

```powershell
scp <your-username>@<sunway-hpc-login-host>:StudyFlow-AI/training/outputs/selection.md training/outputs/
```

```powershell
scp -r <your-username>@<sunway-hpc-login-host>:StudyFlow-AI/training/outputs/baseline training/outputs/
```

**Step 7: try it** (on the HPC, or on your laptop after `pip install onnxruntime tokenizers numpy`):

```bash
python -m training.predict --onnx-dir training/outputs/export/studyflow-nlu "bila deadline FYP proposal" "dah siap #3"
```

## 5. Without the HPC: your own laptop (RTX 4050, 6 GB)

The MiniLM backbone fits on a 6 GB GPU. In PowerShell, in the StudyFlow_AI folder, with Python 3.10–3.12:

```powershell
py -3.12 -m venv training\.venv
```

```powershell
training\.venv\Scripts\python -m pip install "torch>=2.3" --index-url https://download.pytorch.org/whl/cu121
```

```powershell
training\.venv\Scripts\python -m pip install -r training\requirements-train.txt
```

```powershell
training\.venv\Scripts\python -m training.generate_data
```

```powershell
foreach ($seed in 13, 42, 87) { training\.venv\Scripts\python -m training.train --model sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 --seed $seed --batch-size 32 }
```

```powershell
training\.venv\Scripts\python -m training.select_best; training\.venv\Scripts\python -m training.export_onnx; training\.venv\Scripts\python -m training.evaluate --onnx-dir training\outputs\export\studyflow-nlu; training\.venv\Scripts\python -m training.evaluate --baseline
```

If the GPU runs out of memory, use `--batch-size 16`. The larger backbones are better left to the HPC.

## 6. Reading the results

| Measure | Meaning |
|---|---|
| Intent accuracy | Share of messages whose intent is right |
| Intent macro-F1 | Average F1 over the 23 intents, so rare intents count as much as common ones |
| Slot F1 | Task names, dates, durations… found with exactly the right boundaries |
| Whole message right | Intent **and** every slot right: the share the app would fully understand |

* Each set tests something different. **Test** uses sentence patterns the model never saw, so it is hard for
  intents with only a few patterns. **Challenge** is hand-written with different wording. **Real-user** shows real
  use. Report all of them; only real-user results describe real students.
* Use **mean ± sd over the 3 seeds** from `selection.md` when comparing backbones, not a single lucky run.
* The **baseline** is the current app. Its intent names were mapped to the new schema, it has no slot output and
  it cannot recognise small talk or "save the plan" (a button in the app), so the report also shows its accuracy on
  the intents it supports. On this synthetic data it scored 39.6% intent accuracy on test and 29.0% on the
  challenge set (7 Dec 2026). Part of that gap comes from the new, finer label set, so call it a comparison on
  Malaysian-style messages, not a measure of the old chatbot on its own questions.
* The model is chosen on the validation set only. Test sets are scored once, at the end.
* **Why validation has its own templates (first HPC run, 7 Dec 2026):** when validation was a 10% slice of the
  training templates, every backbone scored about 99.6% on it, so the choice between models was decided by noise.
  DistilBERT was picked although MiniLM was clearly better on unseen phrasings (test intent accuracy 75.8% vs
  62.2%). Validation now uses its own held-out templates, like the test set.
* `export_onnx.py` skips a run whose exported model is over the size limit (`MAX_INT8_MB`) and tries the next
  one: DistilBERT broke under full int8 compression (3% agreement) and its safe version was 263 MB.

## 7. Collecting the real-user test set (recommended)

Real messages are the only honest test of how well the model works for students. Keep them **only for testing**;
never add them to training.

1. Ask students (classmates, the earlier survey participants) to write **how they would ask the chatbot** for the
   things in `src/nlu_labels.py`: add a task, ask what is due, say they finished something, ask for a plan…
   A Google Form with one long-answer question per situation works well. Aim for **150 or more** messages and at
   least 5 per intent.
2. Tell them what the messages are for and get consent, as in your user evaluation. Do not collect names.
3. Remove anything personal (names, phone numbers, e-mails, matric numbers) from the messages.
4. Copy `data/real_user_messages_TEMPLATE.csv` to `data/private/real_user_messages.csv` (git-ignored), delete the
   EXAMPLE rows, and add one row per message: the intent, and the message with slots marked like
   `dah siap [FYP chapter 2](TASK)`.
5. The training and evaluation scripts pick the file up automatically and add a `real_user` row to every report.

## 8. Using the model in the app (done in version 1.7)

**Result used.** HPC run 2 (7 December 2026) chose the multilingual MiniLM (validation 79.6 ± 2.8% intent
accuracy over three seeds; test 76.5 ± 3.6%; challenge 81.9 ± 1.4%). The exported seed 13 is ONNX with int8
embeddings, 181.8 MB, agrees with the full-precision model on 99.2% of intents, and scores 72.5% intent accuracy /
95.6% slot F1 on the synthetic test set and 83.2% / 91.6% on the hand-written challenge set. The current rules
score 39.6% / 29.0%.

**Model or rules.** Each message gets a confidence from the model. Three ways of combining were compared on the
**validation** set only (test and challenge were looked at afterwards):

| Rule | Validation | Test | Challenge |
|---|---|---|---|
| Rules only | 35.8% | 39.6% | 29.0% |
| Model only | 72.9% | 72.5% | 83.2% |
| **Model when at least 50% sure, otherwise the rules (used)** | **73.7%** | **73.0%** | **82.2%** |

Rules that go first for clear English commands ("Mark task #3 complete") still do, so those answers are exactly as
before. The model needs about 9 ms per message on a laptop CPU and about 3.4 s to load.

**How the chatbot uses it** (`src/nlu_service.py`, `src/chatbot_service.py`):

1. The model only *reads* the message: intent plus the details (TASK, TASK_REF, WHEN, DURATION, IMPORTANCE,
   DIFFICULTY). For an add, move, done or reopen request, the details are turned into the English command the
   existing proposers already handle (`Add task Accounting quiz due tomorrow 8pm, very hard`), so the same checks
   and the **Confirm change** step apply. Nothing is saved by the model.
2. Malay dates and words go through `english_dates` before the date parser: esok → tomorrow, lusa → day after
   tomorrow, Jumaat depan → next Friday, 8 malam → 8pm, 2359 → 23:59, 15 Disember → 15 December, 2 jam → 2 hours,
   penting → important, susah gila → very hard. If a date still cannot be read, the chatbot asks instead of guessing.
3. For questions, the model's intent picks the answer (deadlines, priority, classes, small talk, ...); the answer is
   computed from the student's data as before. `out_of_scope` gets the polite refusal.
4. The chat page shows whether the model is on, and each reply says whether it was "read by language model" or
   "rules" with the confidence.

**Hosting.** The model is too big for the repository (GitHub refuses files over 100 MB), so it is a **GitHub
release asset**:

```powershell
python training/release/make_model_release.py      # dist/studyflow-nlu.zip (141 MB) + models/studyflow-nlu.json
```

Create a release with the tag `nlu-v1` in the GitHub repository and attach `dist/studyflow-nlu.zip`. The app
downloads it in the background on first use, refuses it if its SHA-256 differs from `models/studyflow-nlu.json`,
unpacks only the three model files (plus the export report) into `models/studyflow-nlu/` and loads it; until then (and for 5 minutes after a failed download, which is then tried again),
the rules answer. On the developer's laptop `training/outputs/export/studyflow-nlu/` is used directly.
`STUDYFLOW_NLU=off` switches the model off; `STUDYFLOW_NLU_DIR` points to another model folder.

**Memory.** Loaded, the model takes about 0.5 GB (about 250 MB for the ONNX session and 260 MB for the
250,000-word multilingual tokenizer), once per server process and shared by all visitors.

**Known limits.**
- All training and test messages are synthetic. The scores say how well the model learnt the generated Malaysian
  phrasing, not how real students write; collect real messages (section 7) to measure that.
- Off-topic questions that look like app questions can be misread with high confidence, e.g. "what is the weather
  tmr" was read as `classes` (100%), because the synthetic data has few such messages. The answer is still computed
  from the student's own data, so nothing wrong is saved.
- `onnxruntime` has no wheel for Python 3.15 yet; there the app uses the rules.

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `$'\r': command not found` | The scripts got Windows line endings. Use `git clone` on the HPC, or run `sed -i 's/\r$//' training/hpc/*` |
| `No GPU visible` in the smoke test | Check `SLURM_PARTITION` and `GPU_REQUEST` in `config.env` (some clusters need `gpu:<type>:1`) |
| `CUDA error: no kernel image` / driver too old | Install PyTorch for an older CUDA: set `TORCH_INDEX_URL` to cu118, delete `training/.venv`, rerun setup |
| `OutOfMemoryError` | Lower the batch size in `candidates.txt` (32 → 16) |
| Loss becomes NaN | Add `--precision fp32` or lower the learning rate in `candidates.txt` |
| `... is not a local folder and is not a valid model identifier` on a compute node | The model was not downloaded: run `python -m training.download_models` on the login node |
| `a "fast" tokenizer is needed` | `pip install sentencepiece protobuf`, then rerun `download_models` |
| Export fails | `export_onnx.py` automatically tries the next-best run. If int8 changes too many answers it keeps a less compressed version (see `export_report.json`, "tried") |
| A job hit the time limit | Raise `TIME_TRAIN` in `config.env` and resubmit (finished runs are kept) |
