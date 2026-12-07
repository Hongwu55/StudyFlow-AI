# shellcheck shell=bash
# Load modules and the Python environment. Sourced by the other scripts after config.env.
# Order: CONDA_ENV from config.env, else the conda env setup_env.sh made (training/.conda), else the venv.

set +u  # module/conda scripts often use unset variables
if [ -n "${MODULES:-}" ]; then
    if ! command -v module >/dev/null 2>&1; then
        for init in /etc/profile.d/modules.sh /etc/profile.d/lmod.sh /usr/share/lmod/lmod/init/bash; do
            [ -f "$init" ] && . "$init" && break
        done
    fi
    module purge >/dev/null 2>&1 || true
    # shellcheck disable=SC2086
    module load $MODULES
fi
_studyflow_conda() {
    . "$(conda info --base)/etc/profile.d/conda.sh"
    conda activate "$1"
}
if [ -n "${CONDA_ENV:-}" ]; then
    _studyflow_conda "$CONDA_ENV"
elif [ -n "${CONDA_PREFIX_DIR:-}" ] && [ -x "$CONDA_PREFIX_DIR/bin/python" ]; then
    _studyflow_conda "$CONDA_PREFIX_DIR"
elif [ -f "$VENV_DIR/bin/activate" ]; then
    . "$VENV_DIR/bin/activate"
fi
set -u
export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TOKENIZERS_PARALLELISM=false
