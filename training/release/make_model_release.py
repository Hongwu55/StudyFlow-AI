"""Pack the exported chatbot model for a GitHub release and write the app's download manifest.

    python training/release/make_model_release.py [--tag nlu-v1]

Makes ``dist/studyflow-nlu.zip`` (model.onnx, tokenizer.json, model_config.json, export_report.json) from
``training/outputs/export/studyflow-nlu/`` and writes ``models/studyflow-nlu.json`` with the release URL, the
zip's SHA-256 and size. Upload the zip as an asset of a GitHub release with the same tag; the app downloads it on
first use and refuses it if the SHA-256 differs (``src/nlu_service.py``). Paths from the training server are
removed from ``export_report.json`` so the zip holds no user names.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPORT = ROOT / 'training' / 'outputs' / 'export' / 'studyflow-nlu'
REPO = 'Hongwu55/StudyFlow-AI'
FILES = ('model.onnx', 'tokenizer.json', 'model_config.json', 'export_report.json')
FIXED_TIME = (2026, 12, 7, 0, 0, 0)        # same bytes on every rebuild


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--tag', default='nlu-v1')
    args = parser.parse_args()
    zip_path = ROOT / 'dist' / 'studyflow-nlu.zip'
    zip_path.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name in FILES:
            data = (EXPORT / name).read_bytes()
            if name == 'export_report.json':
                report = json.loads(data)
                report['run'] = Path(str(report.get('run', ''))).name
                data = (json.dumps(report, indent=2) + '\n').encode('utf-8')
            info = zipfile.ZipInfo(f'studyflow-nlu/{name}', FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    blob = zip_path.read_bytes()
    config = json.loads((EXPORT / 'model_config.json').read_text(encoding='utf-8'))
    manifest = {
        'version': args.tag,
        'url': f'https://github.com/{REPO}/releases/download/{args.tag}/{zip_path.name}',
        'sha256': hashlib.sha256(blob).hexdigest(),
        'bytes': len(blob),
        'backbone': config.get('backbone'),
        'compression': config.get('compression'),
        'model_sha256': config.get('model_sha256'),
        'scores': config.get('scores'),
    }
    out = ROOT / 'models' / 'studyflow-nlu.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'{zip_path.relative_to(ROOT)}: {len(blob) / 1e6:.1f} MB, sha256 {manifest["sha256"]}')
    print(f'wrote {out.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
