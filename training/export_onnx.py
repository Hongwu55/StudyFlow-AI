"""Export the selected model to ONNX, compress it to int8 and check that it still agrees with the PyTorch model.

    python -m training.export_onnx                       # the best run from training/outputs/selection.json
    python -m training.export_onnx --run-dir training/outputs/runs/<run>

Output folder (default training/outputs/export/studyflow-nlu/):
    model.onnx          compressed (int8) model for CPU (what the app loads)
    tokenizer.json      the tokenizer, readable without transformers
    model_config.json   labels, max length, backbone, compression, size, sha256, scores
    export_report.json  agreement with the PyTorch model for each compression tried + scores of the exported model

Compression: the smallest int8 version whose intent answers agree with the PyTorch model on at least --min-agreement
of the test messages is kept (all weights int8, ~118 MB for MiniLM; else only the vocabulary table int8, ~182 MB;
else no compression). Without --run-dir, the runs in selection.json are tried best-first; a run is skipped if its
export fails.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import shutil
import traceback
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SELECTION = HERE / 'outputs' / 'selection.json'
EXPORT_DIR = HERE / 'outputs' / 'export' / 'studyflow-nlu'
# Compression levels, smallest first (int8 dynamic quantisation). Quantising the transformer layers of a small
# model can change some answers; quantising only the vocabulary table (Gather) is nearly lossless. Last: no compression.
QUANT_PLANS = (
    ('int8-all-per-channel', {'per_channel': True}),
    ('int8-embeddings-only', {'op_types_to_quantize': ['Gather']}),
    ('none', None),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _same_frame(a: dict, b: dict) -> bool:
    return a['intent'] == b['intent'] and \
        {(s['label'], s['start'], s['end']) for s in a['slots']} == {(s['label'], s['start'], s['end']) for s in b['slots']}


def export_run(run_dir: Path, out_dir: Path, *, opset: int = 17, quantize: bool = True,
               min_agreement: float = 0.97, keep_fp32: bool = False) -> dict:
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic

    from src.nlu_labels import INTENT_NAMES
    from src.nlu_model import NLUModel
    from training import joint_model as jm
    from training.data_io import eval_sets
    from training.metrics import evaluate_rows

    model, tokenizer, meta = jm.load(run_dir / 'model', 'cpu')
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    class Wrapper(torch.nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, input_ids, attention_mask):
            return self.inner(input_ids, attention_mask)

    sample = tokenizer(['add Accounting quiz due esok 8 malam', 'hi'], padding=True, return_tensors='pt')
    fp32 = out_dir / 'model_fp32.onnx'
    kwargs = dict(input_names=['input_ids', 'attention_mask'], output_names=['intent_logits', 'slot_logits'],
                  dynamic_axes={'input_ids': {0: 'batch', 1: 'sequence'}, 'attention_mask': {0: 'batch', 1: 'sequence'},
                                'intent_logits': {0: 'batch'}, 'slot_logits': {0: 'batch', 1: 'sequence'}},
                  opset_version=opset, do_constant_folding=True)
    if 'dynamo' in inspect.signature(torch.onnx.export).parameters:
        kwargs['dynamo'] = False  # the classic exporter handles dynamic_axes for these encoders reliably
    with torch.no_grad():
        torch.onnx.export(Wrapper(model).eval(), (sample['input_ids'], sample['attention_mask']), str(fp32), **kwargs)

    tokenizer.save_pretrained(out_dir / '_tok')
    shutil.copy(out_dir / '_tok' / 'tokenizer.json', out_dir / 'tokenizer.json')
    shutil.rmtree(out_dir / '_tok')
    final = out_dir / 'model.onnx'
    config = {
        'schema_version': meta['schema_version'], 'intents': meta['intents'], 'bio_labels': meta['bio_labels'],
        'max_length': meta['max_length'], 'pad_token': tokenizer.pad_token, 'pad_token_id': tokenizer.pad_token_id,
        'backbone': meta['backbone'], 'seed': meta.get('seed'), 'run': run_dir.name, 'model_file': 'model.onnx',
        'opset': opset,
        'training_data': 'synthetic Malaysian-student messages (training/generate_data.py); see training/README.md',
    }
    (out_dir / 'model_config.json').write_text(json.dumps(config, indent=2), encoding='utf-8')

    # Try the compression levels smallest-first; keep the first whose answers agree with the PyTorch model.
    sets = eval_sets()
    texts = [r['text'] for r in sets['test']]
    reference = jm.predict(model, tokenizer, texts, max_length=meta['max_length'])
    tried, runtime, chosen = [], None, None
    for name, options in (QUANT_PLANS if quantize else QUANT_PLANS[-1:]):
        if final.exists():
            final.unlink()
        if options is None:
            shutil.copy(fp32, final)
        else:
            quantize_dynamic(str(fp32), str(final), weight_type=QuantType.QInt8, **options)
        runtime = NLUModel(out_dir)
        exported = runtime.predict(texts)
        tried.append({'compression': name, 'model_mb': round(final.stat().st_size / 1e6, 1),
                      'intent_agreement': round(sum(a['intent'] == b['intent']
                                                    for a, b in zip(reference, exported)) / len(texts), 4),
                      'frame_agreement': round(sum(map(_same_frame, reference, exported)) / len(texts), 4)})
        print(json.dumps(tried[-1]), flush=True)
        if tried[-1]['intent_agreement'] >= min_agreement:
            chosen = tried[-1]
            break
    if not keep_fp32:
        for extra in out_dir.glob('model_fp32.onnx*'):
            extra.unlink()

    chosen = chosen or tried[-1]
    scores = {name: evaluate_rows(rows, runtime.predict([r['text'] for r in rows]), INTENT_NAMES)
              for name, rows in sets.items()}
    report = {'run': run_dir.name, **chosen, 'min_agreement': min_agreement,
              'passed': chosen['intent_agreement'] >= min_agreement, 'tried': tried,
              'scores': {name: {'intent_accuracy': r['intent']['accuracy'], 'intent_macro_f1': r['intent']['macro_f1'],
                                'slot_f1': r['slots']['f1'], 'frame_accuracy': r['frame_accuracy']}
                         for name, r in scores.items()}}
    config.update({'compression': chosen['compression'], 'model_mb': chosen['model_mb'],
                   'model_sha256': _sha256(final), 'scores': report['scores'],
                   'exported_at': datetime.now(timezone.utc).isoformat(timespec='seconds')})
    (out_dir / 'model_config.json').write_text(json.dumps(config, indent=2), encoding='utf-8')
    (out_dir / 'export_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('run', 'compression', 'model_mb', 'intent_agreement', 'passed')}),
          flush=True)
    return report


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description='Export the StudyFlow language model to ONNX (int8).')
    p.add_argument('--run-dir', type=Path, help='run to export (default: best-first from selection.json)')
    p.add_argument('--out', type=Path, default=EXPORT_DIR)
    p.add_argument('--opset', type=int, default=17)
    p.add_argument('--no-quantize', action='store_true', help='skip int8 compression (large file)')
    p.add_argument('--keep-fp32', action='store_true', help='also keep the uncompressed model_fp32.onnx')
    p.add_argument('--min-agreement', type=float, default=0.97)
    p.add_argument('--max-mb', type=float, help='largest model.onnx the app can load (default: max_int8_mb of '
                   'selection.json, else 200); a run whose export is bigger is skipped. Not checked with --run-dir.')
    args = p.parse_args(argv)

    max_mb = None
    if args.run_dir:
        candidates = [args.run_dir]
    else:
        if not SELECTION.exists():
            raise SystemExit('No selection.json - run "python -m training.select_best" first, or pass --run-dir.')
        selection = json.loads(SELECTION.read_text(encoding='utf-8'))
        candidates = [Path(r) for r in selection['ranked_runs']]
        max_mb = args.max_mb or selection.get('max_int8_mb') or 200.0
    for run_dir in candidates:
        print(f'Exporting {run_dir} ...', flush=True)
        try:
            report = export_run(run_dir, args.out, opset=args.opset, quantize=not args.no_quantize,
                                min_agreement=args.min_agreement, keep_fp32=args.keep_fp32)
        except Exception:  # noqa: BLE001 - try the next candidate, but show why this one failed
            traceback.print_exc()
            continue
        if report['passed'] and max_mb is not None and report['model_mb'] > max_mb:
            # e.g. DistilBERT on 7 Dec 2026: full int8 broke it (3% agreement), the safe version was 263 MB
            print(f"{report['model_mb']} MB is over the {max_mb:g} MB limit of the app ({report['compression']} "
                  'was the smallest version that agrees with PyTorch); trying the next run.', flush=True)
            continue
        if report['passed']:
            print(f"Exported to {args.out} ({report['compression']}, {report['model_mb']} MB)")
            return
        print(f"Even the uncompressed export disagrees with PyTorch ({report['intent_agreement']:.3f}); "
              'trying the next run.')
    raise SystemExit('No run could be exported within the size limit. See the messages above '
                     '(training/README.md, "Troubleshooting").')


if __name__ == '__main__':
    main()
