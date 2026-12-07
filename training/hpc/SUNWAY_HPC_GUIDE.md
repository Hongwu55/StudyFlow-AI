# Training the StudyFlow chatbot model on the Sunway HPC — step by step

The Sunway HPC is used through **Open OnDemand** in the browser, and its GPU servers run on AWS. You do not
`git clone` there: you upload one zip, unzip it in the browser terminal, and send the training jobs to **Slurm**
(the queue that hands out GPU servers). At the end you download one results zip.

| What | Value from your dashboard |
|---|---|
| Slurm account | `fet_student` (RM2,000 allocation, charged per hour of use) |
| Storage | 25 GB home folder (`/home/user/<your ID>`) |
| GPUs offered | NVIDIA L4, L4 Fractional, L40S, A10G, T4, RTX PRO Server 6000 |
| Partition chosen (7 Dec 2026) | `gpu-4c-l4-1g`: 1× L4, 8 vCPU, 31 GB (`gpu-2c-l4-1g` had no AWS capacity: `InsufficientInstanceCapacity`), `--gres=gpu:l4:1`, QOS `ug`; Python 3.12 and internet on the login node, so `MODULES` stays empty |
| Recommended GPU | **NVIDIA L4** (24 GB). It is fast enough, and these models are small. The large GPUs (L40S, RTX PRO 6000) cost more and are not faster for this job. |

**Rough time and cost (estimates, checked by the smoke test in step 6):** each of the 12 training jobs takes
about 5–30 minutes on an L4. The whole run is about **2–5 GPU-hours** plus a few minutes per job while AWS starts
the server. To see the price, click **GPU Resources (NVIDIA L4)** on the dashboard, then multiply it by about
5 hours. That should use only a small part of the RM2,000.

**Storage plan (25 GB):**

| Item | Size |
|---|---|
| Python environment with PyTorch | ~6–7 GB |
| Downloaded backbones | ~3 GB |
| 12 trained runs | ~8–9 GB |

That totals ~18 GB. The results zip leaves the run weights out, and `free_space.sh` deletes them after you have
downloaded the results.

---

## Step 1 — Make the upload zip (on your laptop)

In PowerShell, inside the `StudyFlow_AI` folder:

```powershell
python training/hpc/make_upload_zip.py
```

This makes `dist/studyflow_hpc_upload.zip` (about 0.2 MB). It holds one folder, `studyflow_hpc/`, containing:

- the training scripts;
- the chatbot code they need;
- the app's evaluation questions, which are kept out of the training data.

The zip contains no database, survey answers or passwords. It also converts the scripts to Linux line endings.

## Step 2 — Upload it

1. On the HPC website, open **Files → Home Directory**.
2. Click **Upload** and choose `dist/studyflow_hpc_upload.zip`.

## Step 3 — Open a terminal and unzip

In **Files → Home Directory**, click **Open in Terminal**. A terminal on the login node opens in a new browser tab.
Then run:

```bash
cd ~
unzip -o studyflow_hpc_upload.zip      # if "unzip: command not found":  python3 -m zipfile -e studyflow_hpc_upload.zip .
cd studyflow_hpc
ls                                     # evaluation  src  training
```

All later commands are run **inside `~/studyflow_hpc`**. If you open a new terminal, run `cd ~/studyflow_hpc` first.

## Step 4 — Look at the cluster and fill in `config.env`

```bash
bash training/hpc/check_cluster.sh | tee training/cluster_info.txt
```

This changes nothing. It prints:

- the partitions (groups of servers) and their GPUs;
- your Slurm accounts;
- Python, conda and software modules;
- whether this node can reach the internet;
- your free space.

Now edit **`training/hpc/config.env`**. Either open it in **Files** (go to `studyflow_hpc/training/hpc/`, click
the ⋮ menu next to `config.env`, then **Edit**, then **Save**), or run `nano training/hpc/config.env`.

- **`SLURM_PARTITION`**: the GPU partition with **L4** GPUs. Look at the "Partitions with GPUs" part of the
  output: the GRES column shows `gpu:...` and the name usually mentions the GPU. Partitions such as
  `cpu-16c-cmp` (the one in the JupyterLab form) have no GPU. Use only a partition your account appears under in
  "Your Slurm accounts".
- **`SLURM_ACCOUNT`** is already `fet_student`.
- **`MODULES`**: leave it empty unless "Python" lists no Python 3.10 or newer **and** "Conda" finds nothing. In
  that case, put a module name from the "Modules" part here, e.g. `python/3.11` or `miniforge3`.
- If the GPU nodes have fewer than 4 CPUs, lower `CPUS_PER_TASK` (the CPU column of the GPU partition).

> Not sure? Paste the output of `cat training/cluster_info.txt` to Claude. It holds no passwords, and Claude will
> tell you exactly what to put in `config.env`.

## Step 5 — Install everything (once, about 15 minutes)

```bash
nohup bash training/hpc/setup_env.sh > training/setup.log 2>&1 &
tail -f training/setup.log            # Ctrl+C stops watching; the setup keeps running
```

`nohup ... &` keeps the setup running even if the browser terminal closes. The setup script:

1. Makes a Python environment. It uses a venv, or a conda environment if no suitable Python exists.
2. Installs PyTorch for the GPU and the training packages.
3. Downloads the 4 backbone models.
4. Generates the Malaysian training data.

When it ends, the log should show:

- `Data check: the generated data is identical to the laptop copy`;
- `Setup finished.`

`GPU visible here: False` is normal: the login node has no GPU.

If the setup stops with an error, fix the cause (see Troubleshooting) and run the same command again. Finished
steps are fast the second time.

## Step 6 — Smoke test on one GPU (5–10 minutes)

```bash
bash training/hpc/submit_all.sh --smoke
squeue -u $USER                        # ST column: PD/CF = waiting for AWS to start the GPU server, R = running
```

A cloud GPU server can take **3–10 minutes to start**, so a job sitting in `PD` or `CF` at first is normal. When
the job has gone from `squeue`, read its log:

```bash
ls training/outputs/logs/
cat training/outputs/logs/studyflow-nlu-smoke-*.out
```

It should show the GPU name (e.g. `NVIDIA L4`) and end with **`Smoke test passed`**. Do not start the full run
until this passes. Note how many minutes the training part took; it helps estimate the full run.

## Step 7 — Full run: 4 models × 3 seeds, then export (about 1–3 hours)

```bash
bash training/hpc/submit_all.sh
```

This submits:

- **12 training jobs** (a Slurm job array, at most 4 at a time);
- **one export job**, which starts by itself when all 12 have ended.

The export job does four things:

1. Picks the best model on the validation set, among models small enough for the free Streamlit server.
2. Compresses it to ONNX int8.
3. Scores it and the current rule-based chatbot.
4. Packs the results.

Ways to watch:

```bash
squeue -u $USER                                   # what is waiting / running
sacct -X -u $USER --format=JobID,JobName%22,State,Elapsed --starttime today   # what has finished, and how long it took
tail -n 5 training/outputs/logs/studyflow-nlu-*.out   # latest lines of each training log
```

You can also follow it on the website under **Jobs → Active Jobs**. You may close the browser: the jobs keep
running. When the export job has finished:

```bash
cat training/outputs/logs/studyflow-nlu-export-*.out | tail -n 25
cat training/outputs/selection.md                 # the comparison table (mean ± sd over 3 seeds)
```

## Step 8 — Download the results

1. In **Files**, open `studyflow_hpc/training/outputs/`.
2. Tick **`studyflow_results.zip`**, then click **Download**.

The zip is about 100–200 MB. It contains:

- the exported model `export/studyflow-nlu/` (`model.onnx`, `tokenizer.json`, `model_config.json`);
- `selection.md`;
- each run's scores and reports;
- the baseline;
- the logs.

On your laptop, open PowerShell **in the `StudyFlow_AI` folder** and unzip it there (the zip already contains the `training/outputs/...`
paths):

```powershell
Expand-Archive -Path "$HOME\Downloads\studyflow_results.zip" -DestinationPath . -Force
```

`training/outputs/` is git-ignored. How the chatbot uses the exported model, and how it is published as a GitHub
release asset (the model file is too big for the repository), is in `training/README.md`, section 8.

## Step 9 — Tidy up

After the download has worked:

```bash
bash training/hpc/free_space.sh --run-models     # deletes the 12 runs' PyTorch weights (~8 GB); scores stay
```

Keep the environment and the backbones (`--all` deletes them) until the chatbot work is finished, in case a model
must be trained again.

**Billing:** jobs are charged only while they run, but an **Interactive App** session (JupyterLab, Desktop,
VSCode) is charged for as long as it is open, even when idle. Close those sessions under **My Interactive
Sessions** (Delete) when you finish. This guide does not need any of them.

## Running again after the code or data changed

1. **Keep the previous results.** Download `studyflow_results.zip` first and rename it on your laptop, e.g. to
   `studyflow_results_run1.zip`.
2. **Make room and move the old results aside** on the HPC. The old run weights are about 8 GB, and the 25 GB
   folder cannot hold two full runs:

   ```bash
   cd ~/studyflow_hpc
   bash training/hpc/free_space.sh --run-models
   mv training/outputs training/outputs_run1
   ```

3. **Upload the new code.** Make a new zip on the laptop (step 1), upload it (step 2), then run `cd ~ && unzip -o
   studyflow_hpc_upload.zip && cd studyflow_hpc`. This replaces the code. The Python environment, the downloaded
   models and `outputs_run1` stay.
4. **Rebuild the data:** run step 5 again. It is quick now, because everything is installed. Check for
   `Data check: ... identical`.
5. **Start the run:** `bash training/hpc/submit_all.sh` (the smoke test is not needed again), then steps 7–8.

---

## Troubleshooting

| What you see | What to do |
|---|---|
| `ERROR: set SLURM_PARTITION` | Step 4: put the GPU partition name in `config.env`. |
| `Invalid account or account/partition combination` | Your account cannot use that partition. Pick one listed under "Your Slurm accounts" in `cluster_info.txt`. |
| `Requested node configuration is not available` | The request is bigger than the server: lower `CPUS_PER_TASK` (4 → 2) and keep `MEM=""`. If the GRES column of the partition is empty, set `GPU_REQUEST=""`. |
| Job stays `PD` with reason `Resources` / `ReqNodeNotAvail` / `BeginTime` for more than 30 min | AWS has no free server of that type right now. Wait, or switch `SLURM_PARTITION` to the A10G or T4 partition. |
| Smoke log: `No GPU visible` | The job got no GPU: use `GPU_REQUEST="gpu:1"`, or the exact form shown in the GRES column (e.g. `gpu:l4:1`). |
| `CUDA error: no kernel image` or `driver too old` | PyTorch does not match the server's CUDA. Check `nvidia-smi` in the smoke log, set `TORCH_INDEX_URL` to `.../cu118` (old driver) or `.../cu128` (RTX PRO 6000), delete `training/.venv` and run step 5 again. |
| `CUDA out of memory` (T4 / L4 Fractional) | In `training/hpc/candidates.txt`, change the last number (batch size) of that model from 32 to 16. |
| `Disk quota exceeded` | Run `bash training/hpc/free_space.sh` to see sizes. Removing the XLM-R line from `candidates.txt` saves ~3.5 GB; it is too big for the app anyway and is only a reference. |
| Setup: pip or the model download cannot connect | The "Internet" part of `cluster_info.txt` shows no access from the login node. Ask Sunway HPC support how to reach PyPI and huggingface.co (often a proxy), or ask Claude for the offline route. |
| `ERROR: no Python 3.10+ and no conda found` | Put a Python or conda module from the "Modules" list in `MODULES` (step 4) and run step 5 again. |
| One training job failed, the others finished | The export still runs with the finished runs. Read that job's log (`studyflow-nlu-<array>_<n>.out`). |
| `WARNING: the generated data differs from the laptop copy` | The zip is out of date. Make a new zip (step 1), upload it, unzip with `-o`, and run step 5 again. |

To cancel everything that is still waiting or running: `scancel -u $USER`.

**Never run training directly in the terminal.** The terminal is the shared login node and has no GPU. Always
use `submit_all.sh`, so the work goes to a GPU server through Slurm.
