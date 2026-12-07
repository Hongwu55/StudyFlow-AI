#!/bin/bash
#SBATCH --job-name=studyflow-nlu-export
#SBATCH --output=training/outputs/logs/%x-%j.out
#SBATCH --nodes=1
#SBATCH --ntasks=1
# Runs after all training jobs: compare runs, export the best to ONNX int8, score it and the old rule-based chatbot.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?run this through sbatch / submit_all.sh}"
export PROJECT_ROOT="$PWD"
source training/hpc/config.env
source training/hpc/activate.sh
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

python -m training.select_best --max-int8-mb "$MAX_INT8_MB"
python -m training.export_onnx
python -m training.evaluate --onnx-dir training/outputs/export/studyflow-nlu
python -m training.evaluate --baseline
bash training/hpc/pack_results.sh
echo
echo "Finished. Download training/outputs/studyflow_results.zip (training/hpc/SUNWAY_HPC_GUIDE.md, step 8)."
