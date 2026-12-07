#!/bin/bash
#SBATCH --job-name=studyflow-nlu-smoke
#SBATCH --output=training/outputs/logs/%x-%j.out
#SBATCH --nodes=1
#SBATCH --ntasks=1
# 5-minute check that the GPU, environment and offline models work, before spending hours on the full run.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?run this through sbatch / submit_all.sh}"
export PROJECT_ROOT="$PWD"
source training/hpc/config.env
source training/hpc/activate.sh
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

nvidia-smi || true
python - <<'EOF'
import torch
assert torch.cuda.is_available(), 'No GPU visible - check GPU_REQUEST / partition in config.env'
print('GPU:', torch.cuda.get_device_name(0), '| bf16:', torch.cuda.is_bf16_supported())
EOF
MODEL=$(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' training/hpc/candidates.txt | head -1 | awk '{print $1}')
python -m training.train --model "$MODEL" --smoke --out training/outputs/smoke/run
python -m training.export_onnx --run-dir training/outputs/smoke/run --out training/outputs/smoke/export --min-agreement 0
echo "Smoke test passed. Now run: bash training/hpc/submit_all.sh"
