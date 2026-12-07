#!/bin/bash
# Show what uses the 25 GB home folder, and free space AFTER you have downloaded the results:
#   bash training/hpc/free_space.sh                 # only shows the sizes
#   bash training/hpc/free_space.sh --run-models    # deletes the PyTorch weights of every run (metrics and reports
#                                                   # stay; the exported ONNX model in outputs/export is kept)
#   bash training/hpc/free_space.sh --all           # also deletes the Python environment and downloaded backbones
set -euo pipefail
cd "$(dirname "$0")/../.."
source training/hpc/config.env 2>/dev/null || true

du -sh training/.venv training/.conda training/hf_cache training/outputs/runs training/outputs/export 2>/dev/null || true
df -h "$HOME" | tail -1

case "${1:-}" in
    --run-models)
        rm -rf training/outputs/runs/*/model training/outputs/smoke
        echo "Deleted the run weights." ;;
    --all)
        rm -rf training/outputs/runs/*/model training/outputs/smoke training/.venv training/.conda training/hf_cache
        echo "Deleted the run weights, the Python environment and the downloaded backbones." ;;
    "") ;;
    *) echo "Unknown option $1" >&2; exit 1 ;;
esac
df -h "$HOME" | tail -1
