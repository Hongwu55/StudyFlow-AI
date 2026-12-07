#!/bin/bash
# Look around the cluster before filling in training/hpc/config.env (run on the login node, changes nothing):
#   bash training/hpc/check_cluster.sh | tee training/cluster_info.txt
# Prints partitions and GPU types, your Slurm accounts, Python / conda / modules, internet access and free space.
# The output holds no passwords; you can paste it to Claude to get config.env filled in.
cd "$(dirname "$0")/../.." || exit 1
section() { printf '\n===== %s =====\n' "$1"; }

section "Host"
echo "$(hostname)  |  user $USER  |  folder $PWD  |  $(date)"

section "Partitions (sinfo -s)"
sinfo -s 2>&1 || echo "sinfo not found"

section "Partitions with GPUs, CPUs, memory (MB) and time limit"
sinfo -o '%P|%G|%c|%m|%l|%D|%a' 2>&1 | column -t -s '|' 2>/dev/null || sinfo -o '%P %G %c %m %l %D %a' 2>&1

section "Your Slurm accounts and QOS"
sacctmgr -nP show assoc user="$USER" format=account,partition,qos 2>&1 | sort -u | head -20

section "Python"
for c in python3 python3.13 python3.12 python3.11 python3.10 python; do
    command -v "$c" >/dev/null 2>&1 && echo "$c -> $(command -v "$c") ($("$c" --version 2>&1))"
done
python3 -c 'import venv, ensurepip; print("python3 can make venvs: yes")' 2>/dev/null || echo "python3 can make venvs: NO"

section "Conda"
for c in conda mamba micromamba; do command -v "$c" >/dev/null 2>&1 && echo "$c -> $(command -v "$c")"; done
ls -d /app/application/shared/* 2>/dev/null | head -20

section "Modules (python / conda / cuda)"
if command -v module >/dev/null 2>&1 || [ -f /etc/profile.d/modules.sh ] || [ -f /etc/profile.d/lmod.sh ]; then
    for init in /etc/profile.d/modules.sh /etc/profile.d/lmod.sh; do [ -f "$init" ] && . "$init" && break; done
    module -t avail 2>&1 | grep -iE 'python|conda|forge|mamba|cuda|pytorch|torch' | head -40
else
    echo "no module system"
fi

section "Internet from this node"
for url in https://huggingface.co https://pypi.org/simple/pip/ https://download.pytorch.org/whl/; do
    code=$(curl -s -o /dev/null -m 15 -w '%{http_code}' "$url" 2>/dev/null)
    echo "$url -> ${code:-no answer}"
done

section "Space"
df -h "$HOME" 2>&1 | tail -n +1
quota -s 2>/dev/null || true
du -sh "$PWD" 2>/dev/null
echo
echo "Done. Fill in SLURM_PARTITION (a GPU partition, NVIDIA L4 recommended) in training/hpc/config.env."
