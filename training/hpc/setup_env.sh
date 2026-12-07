#!/bin/bash
# One-time setup on the Sunway HPC LOGIN node (the terminal from Files > Open in Terminal; it has internet):
#   bash training/hpc/setup_env.sh
# Creates the Python environment, installs PyTorch + packages, downloads the backbones and generates the data.
# Takes 10-20 minutes and needs about 10 GB of the 25 GB home folder. Safe to run again if it stops half-way.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PROJECT_ROOT="$PWD"
source training/hpc/config.env

# Only one setup at a time: two at once (e.g. a second start while the nohup one is still running) break pip
if command -v flock >/dev/null 2>&1; then
    exec 9>training/.setup.lock
    if ! flock -n 9; then
        echo "ERROR: setup_env.sh is already running. Watch it with: tail -f training/setup.log" >&2
        exit 1
    fi
fi

# pip, tried a second time if it fails (a network blip or a half-written file on the shared file system)
pip_install() {
    python -m pip install "$@" && return 0
    echo "pip failed; trying once more in 10 seconds ..." >&2
    sleep 10
    python -m pip install "$@"
}

# A Python 3.10-3.13 that can make virtual environments
pick_python() {
    local c
    for c in "$PYTHON_BIN" python3.12 python3.11 python3.10 python3; do
        command -v "$c" >/dev/null 2>&1 || continue
        "$c" -c 'import sys, venv, ensurepip; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))' \
            >/dev/null 2>&1 && { command -v "$c"; return 0; }
    done
    return 1
}

source training/hpc/activate.sh              # loads the modules (and the environment, if it exists already)
if [ -z "$CONDA_ENV" ] && [ ! -x "$CONDA_PREFIX_DIR/bin/python" ] && [ ! -f "$VENV_DIR/bin/activate" ]; then
    if PY=$(pick_python); then
        echo "Creating virtual environment in $VENV_DIR with $PY"
        "$PY" -m venv "$VENV_DIR"
    elif command -v conda >/dev/null 2>&1; then
        echo "No Python 3.10+ with venv found; creating a conda environment in $CONDA_PREFIX_DIR"
        conda create -y -p "$CONDA_PREFIX_DIR" python=3.11 pip
    else
        echo "ERROR: no Python 3.10+ and no conda found. Run training/hpc/check_cluster.sh and put a Python or" >&2
        echo "conda module name in MODULES (training/hpc/config.env), then run this script again." >&2
        exit 1
    fi
    source training/hpc/activate.sh
fi
echo "Python: $(command -v python) ($(python --version 2>&1))"

pip_install --upgrade pip
pip_install "torch>=2.3" --index-url "$TORCH_INDEX_URL"
pip_install -r training/requirements-train.txt
python -c 'import torch, transformers, onnxruntime; print("packages ok: torch", torch.__version__, "| transformers", transformers.__version__)'

mkdir -p "$HF_HOME" training/outputs/logs
python -m training.download_models
SHIPPED_STATS=$(mktemp)
cp training/data/generated/stats.json "$SHIPPED_STATS" 2>/dev/null || true
python -m training.generate_data
if cmp -s "$SHIPPED_STATS" training/data/generated/stats.json; then
    echo "Data check: the generated data is identical to the laptop copy (stats.json matches)."
else
    echo "WARNING: the generated data differs from the laptop copy (stats.json). Re-make the upload zip." >&2
fi
rm -f "$SHIPPED_STATS"

python - <<'EOF'
import torch
print('torch', torch.__version__, '| CUDA build', torch.version.cuda,
      '| GPU visible here:', torch.cuda.is_available(), '(normal to be False on a login node)')
EOF
echo
du -sh "$VENV_DIR" "$CONDA_PREFIX_DIR" "$HF_HOME" 2>/dev/null || true
echo
echo "Setup finished. Next:"
echo "  bash training/hpc/submit_all.sh --smoke   # 5-minute check on a GPU node"
echo "  bash training/hpc/submit_all.sh           # all models x seeds, then export"
