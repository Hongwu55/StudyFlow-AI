#!/bin/bash
#SBATCH --job-name=studyflow-nlu
#SBATCH --output=training/outputs/logs/%x-%A_%a.out
#SBATCH --nodes=1
#SBATCH --ntasks=1
# Partition, account, GPU, CPUs, memory, time and --array are passed by submit_all.sh (from config.env).
# Array task i trains model (i / number_of_seeds) from candidates.txt with seed (i % number_of_seeds).
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?run this through sbatch / submit_all.sh}"
export PROJECT_ROOT="$PWD"
source training/hpc/config.env
source training/hpc/activate.sh
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1   # use the models downloaded by setup_env.sh

mapfile -t LINES < <(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' training/hpc/candidates.txt)
read -ra SEED_LIST <<< "$SEEDS"
INDEX=${SLURM_ARRAY_TASK_ID:-0}
read -r MODEL LR BATCH <<< "${LINES[$((INDEX / ${#SEED_LIST[@]}))]}"
SEED=${SEED_LIST[$((INDEX % ${#SEED_LIST[@]}))]}
OUT="training/outputs/runs/${MODEL//\//_}-s${SEED}"

echo "task $INDEX: $MODEL seed $SEED lr $LR batch $BATCH -> $OUT on $(hostname)"
nvidia-smi --query-gpu=name,memory.total --format=csv || true
python -m training.train --model "$MODEL" --seed "$SEED" --lr "$LR" --batch-size "$BATCH" --out "$OUT"
