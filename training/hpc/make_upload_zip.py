"""Build the zip to upload to the Sunway HPC (it takes uploads, not git clone). Run on your laptop:

    python training/hpc/make_upload_zip.py          ->  dist/studyflow_hpc_upload.zip  (about 0.2 MB)

The zip holds one folder, studyflow_hpc/, with only what training needs: training/ (without results, environments
or downloaded models), the src/ modules and evaluation/common.py + ai_scenarios.py (to score the current rule-based
chatbot and to keep the app's test questions out of the training data).
No database, survey data or secrets. Text files get Linux line endings so the bash and Slurm scripts run.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'dist' / 'studyflow_hpc_upload.zip'
TOP = 'studyflow_hpc'
TEXT = {'.py', '.sh', '.slurm', '.env', '.txt', '.md', '.tsv', '.csv', '.json', '.cfg', '.toml'}
SKIP_DIRS = {'outputs', '.venv', '.conda', 'hf_cache', '__pycache__', 'private', '.pytest_cache'}


def wanted() -> list[Path]:
    files = [p for p in (ROOT / 'training').rglob('*') if p.is_file()
             and not SKIP_DIRS & set(p.relative_to(ROOT).parts)
             and not (p.parent.name == 'generated' and p.suffix == '.jsonl')   # setup_env.sh makes these again
             and p.name != 'cluster_info.txt']
    files += [p for p in (ROOT / 'src').glob('*.py')]
    # common.py scores the rule-based chatbot; ai_scenarios.py holds the app's test questions, which
    # generate_data.py must keep OUT of the training data (without it the HPC data would differ from the laptop's)
    files += [ROOT / 'evaluation' / name for name in ('__init__.py', 'common.py', 'ai_scenarios.py')]
    return sorted(files)


def build(out: Path = OUT) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix('.tmp')
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zf:
        for path in wanted():
            rel = path.relative_to(ROOT).as_posix()
            data = path.read_bytes()
            if path.suffix in TEXT or path.name == 'candidates.txt':
                data = data.replace(b'\r\n', b'\n')
            info = zipfile.ZipInfo(f'{TOP}/{rel}', date_time=(2026, 12, 7, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o100755 if path.suffix in {'.sh', '.slurm'} else 0o100644) << 16
            zf.writestr(info, data)
    tmp.replace(out)
    return out


def main() -> None:
    out = build(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
    print(f'{out}  ({len(names)} files, {out.stat().st_size / 1e6:.2f} MB)')


if __name__ == '__main__':
    main()
