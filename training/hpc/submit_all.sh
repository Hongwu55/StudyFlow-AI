#!/bin/bash
# Submit the training jobs to Slurm (run on the login node, after setup_env.sh):
#   bash training/hpc/submit_all.sh --smoke    # one short GPU job to check the setup
#   bash training/hpc/submit_all.sh            # every model x seed (job array), then export when all have ended
# Watch with:  squeue -u $USER      Logs:  training/outputs/logs/      Cancel:  scancel <jobid>
set -euo pipefail
cd "$(dirname "$0")/../.."
export PROJECT_ROOT="$PWD"
source training/hpc/config.env
mkdir -p training/outputs/logs

if [ -z "$SLURM_PARTITION" ]; then
    echo "ERROR: set SLURM_PARTITION in training/hpc/config.env (bash training/hpc/check_cluster.sh lists them)." >&2
    exit 1
fi
OPTS=(--partition="$SLURM_PARTITION" --cpus-per-task="$CPUS_PER_TASK")
[ -n "$GPU_REQUEST" ] && OPTS+=(--gres="$GPU_REQUEST")
[ -n "$MEM" ] && OPTS+=(--mem="$MEM")
[ -n "$SLURM_ACCOUNT" ] && OPTS+=(--account="$SLURM_ACCOUNT")
[ -n "$SLURM_QOS" ] && OPTS+=(--qos="$SLURM_QOS")

if [ "${1:-}" = "--smoke" ]; then
    JOB=$(sbatch --parsable "${OPTS[@]}" --time=00:30:00 training/hpc/smoke_test.slurm)
    echo "Smoke test submitted: job ${JOB%%;*}. Log: training/outputs/logs/studyflow-nlu-smoke-${JOB%%;*}.out"
    exit 0
fi

N_MODELS=$(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' training/hpc/candidates.txt | wc -l)
read -ra SEED_LIST <<< "$SEEDS"
N_JOBS=$((N_MODELS * ${#SEED_LIST[@]}))
TRAIN=$(sbatch --parsable "${OPTS[@]}" --time="$TIME_TRAIN" --array="0-$((N_JOBS - 1))%${MAX_PARALLEL}" \
        training/hpc/train_array.slurm)
TRAIN=${TRAIN%%;*}
# afterany: export even if one model failed (select_best uses the runs that finished)
EXPORT=$(sbatch --parsable "${OPTS[@]}" --time="$TIME_EXPORT" --dependency="afterany:${TRAIN}" \
         training/hpc/export.slurm)
EXPORT=${EXPORT%%;*}
echo "Submitted $N_JOBS training jobs ($N_MODELS models x ${#SEED_LIST[@]} seeds) as array job $TRAIN"
echo "Export + evaluation job $EXPORT starts when they have all ended."
echo "Check progress: squeue -u \$USER    |   logs in training/outputs/logs/"
