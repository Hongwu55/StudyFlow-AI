# Plan: training an AI model once HPC access is granted

> **Update (6 December 2026):** the training kit is now built. It is in [`training/`](../training/README.md)
> (step-by-step guide for Sunway HPC, Malaysian-style training data, Slurm scripts, evaluation and ONNX export).
> It uses a finer label set than this file: 23 intents and 6 slot types, listed in `src/nlu_labels.py`.
> Where the two differ, follow `training/README.md`.

StudyFlow AI does not use a trained model today. Prioritisation, scheduling and reminders are explainable
rules and algorithms, and the offline chatbot recognises questions with hand-written patterns
(`INTENT_RULES` and `classify_intent` in `src/chatbot_service.py`). The report lists this as a limitation
and proposes a trained model as future work (Chapter 5, Future Work item 1). This file is the step-by-step
plan for that work.

## What to train, and why this model

**Train an intent classifier for the chatbot.** It reads a question such as *"what should I tackle first?"* and
predicts one of the existing intents:

| Intent | Example |
|---|---|
| `priority` | What should I work on first? |
| `deadlines` | What is due this week? |
| `today_plan` | What should I do tonight? |
| `schedule_suggestion` | Plan my study time for tomorrow |
| `free_time` | Am I free on Friday afternoon? |
| `sessions` | Show my study sessions |
| `reminders` | Any reminders? |
| `preferences` | What are my study hours? |
| `overview` | How am I doing this week? |
| `task_lookup` | When is the marketing report due? |
| `help` | What can you do? |
| `create_task` | Add quiz revision due Thursday 8pm |
| `fallback` | Anything the assistant cannot answer |

Why this model and not another:

- It fixes the chatbot's biggest limitation: questions worded differently from the rules fall through to the
  fallback answer.
- It is a small, well-defined supervised task with a clear baseline, the current rules, so the improvement can be
  measured.
- **It is safe.** The model only chooses the intent. The answer is still computed from the student's own data, and
  every change still needs confirmation. A wrong prediction can give an unhelpful answer, but it cannot change data.
- Learning prioritisation weights would need weeks of real usage data, which does not exist yet. That remains
  later future work.

## Step 1: build the dataset (now, no HPC needed)

1. **Collect questions.**
   - Start from the chatbot test questions in `tests/test_chatbot.py` and `evaluation/ai_scenarios.py`.
   - Add the answers to the form item *"Write two or three questions you would ask a study-assistant chatbot"*.
     The importer writes these to `data/*_open_answers.csv`.
2. **Write paraphrases.**
   - Write 40–80 paraphrases per intent: formal and casual wording, typos, Malaysian English, and short forms
     like "hw" and "asg".
   - You can draft paraphrases with an AI tool. If you do, keep them in a separate file and declare it in the
     Declaration of AI Use.
   - Remove questions that contain real names or personal details.
3. **Label each question.**
   - Save the dataset as `data/intent_dataset.csv` with the columns `text,intent,source`.
   - `source` is one of `tests`, `survey` or `paraphrase`.
   - Have a friend label 50 questions independently, then compute the agreement (Cohen's kappa) to show that the
     labels are reliable.
4. **Split the data.**
   - Split 70/15/15 into train, validation and test sets, stratified by intent.
   - Put all survey questions in the test set, so that the test measures real students' wording.
   - Never tune anything on the test set.

Target: at least 600 labelled questions.

## Step 2: baseline on your own laptop (now, no HPC needed)

1. **Install the packages.** Run `pip install scikit-learn` in a separate virtual environment. Do not add it to the
   app's `requirements.txt` yet.
2. **Train the classifier.**
   - Train **TF-IDF (word 1–2-grams and character 3–5-grams) + logistic regression**.
   - Choose the regularisation strength C on the validation set.
3. **Evaluate it** on the test set against the current `classify_intent` rules. Report:
   - accuracy and macro-F1
   - a confusion matrix
   - accuracy on the survey-only questions
   - prediction time per question

This baseline runs in seconds on a laptop. If it already beats the rules clearly, it may be all you need.

## Step 3: fine-tune a small transformer on HPC (when access is granted)

1. **Ask the HPC team three things:**
   - how to load Python and CUDA (`module load …`)
   - which GPU partition and account name to use in SLURM
   - where to store files: home or scratch
2. **Set up the environment.** In a virtual environment or conda environment on the cluster, install `torch`,
   `transformers`, `datasets`, `scikit-learn` and `pandas`.
   - Many clusters have no internet on the compute nodes. Download the model on the login node first, for example
     with `huggingface-cli download distilbert-base-uncased`.
3. **Choose models.**
   - `distilbert-base-uncased` (66M parameters) and `sentence-transformers/all-MiniLM-L6-v2` (22M).
   - Both fine-tune in minutes on one GPU.
4. **Train.**
   - Settings: 5–10 epochs, learning rate 2e-5 to 5e-5, batch size 16–32, early stopping on validation macro-F1.
   - Run 3 random seeds and report the mean and standard deviation.
   - A typical SLURM job script looks like this (fill in the names your HPC team gives you):

```bash
#!/bin/bash
#SBATCH --job-name=studyflow-intent
#SBATCH --partition=<gpu-partition>
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --output=logs/%x-%j.out
module load <python-module> <cuda-module>
source ~/venvs/studyflow/bin/activate
python train_intent.py --model distilbert-base-uncased --data data/intent_dataset.csv --seed $SEED --out runs/$SLURM_JOB_ID
```

5. **Run the jobs.**
   - Submit with `sbatch --export=SEED=1 train_intent.sbatch`, and the same for seeds 2 and 3.
   - Check progress with `squeue -u $USER`.
   - Copy the `runs/` results and the best model back to your laptop.

## Step 4: compare and decide

| Model | Accuracy | Macro-F1 | Survey-only accuracy | Time per question | Size |
|---|---|---|---|---|---|
| Current rules (`classify_intent`) | | | | | 0 MB |
| TF-IDF + logistic regression | | | | | |
| DistilBERT (fine-tuned) | | | | | |
| MiniLM (fine-tuned) | | | | | |

**Adopt a model only if all of these hold:**

- it beats the rules on macro-F1 on the test set;
- it does not get worse on any intent the rules already handle well;
- it answers in well under the 2-second response target (NFR, test NFT07) on a normal laptop.

The ONNX-exported MiniLM or the TF-IDF model are the most realistic choices for the free Streamlit hosting, which
has about 1 GB of memory.

## Step 5: integrate safely (if adopted)

1. **Keep the rules first.** Commands that create tasks (with confirmation) and exact `#id` look-ups stay
   rule-based.
2. **Use the model as a second opinion.** Call it only when the rules return `fallback`, and accept its prediction
   only above a confidence threshold (for example 0.7) chosen on the validation set.
3. **Add tests.** Include the new paraphrases in `tests/test_chatbot.py`. Check that every existing test still
   passes.
4. **Document the model** in the README, the report (Chapters 3 and 4) and the Declaration of AI Use. Include a short
   model card: data, intended use, limitations.

## What to record for the report and logbook

- **Dates:** when HPC access was requested (7 November 2026) and granted.
- **Dataset:** size and label agreement.
- **Training:** the job settings, the training time, and the GPU type.
- **Results:** the comparison table, the confusion matrix, and the decision with its reasons.

If access is still not granted before the deadline, keep the plan as future work in the report. The TF-IDF
baseline (Steps 1–2) can still be completed and reported as preliminary work.
