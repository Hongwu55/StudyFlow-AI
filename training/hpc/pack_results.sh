#!/bin/bash
# Put everything worth bringing home into ONE zip (run by export.slurm at the end; can also be run by hand):
#   bash training/hpc/pack_results.sh
# -> training/outputs/studyflow_results.zip : the exported ONNX model, the comparison table, every run's scores and
#    reports, the baseline and the logs. The large PyTorch weights of the runs are left out.
# Download it from Files (tick it, then Download) and unzip it into the StudyFlow_AI folder on your laptop.
set -euo pipefail
cd "$(dirname "$0")/../.."
source training/hpc/config.env
source training/hpc/activate.sh

python - <<'EOF'
import zipfile
from pathlib import Path

out = Path('training/outputs/studyflow_results.zip')
skip_dirs = {'model', 'smoke', '__pycache__'}
files = [p for p in sorted(Path('training/outputs').rglob('*'))
         if p.is_file() and p != out and not skip_dirs & set(p.parts) and p.suffix != '.zip']
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
    for p in files:
        zf.write(p, p.as_posix())
print(f'{out}: {len(files)} files, {out.stat().st_size / 1e6:.1f} MB')
if not Path('training/outputs/export/studyflow-nlu/model.onnx').exists():
    print('NOTE: no exported model yet (training/outputs/export/studyflow-nlu/model.onnx) - check the logs.')
EOF
