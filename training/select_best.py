"""Compare all finished training runs and choose the model to export.

    python -m training.select_best [--max-int8-mb 200]

For every backbone: mean +- standard deviation over its seeds. The backbone is chosen on the VALIDATION score only
(test sets are not used for choosing), among backbones whose int8 model fits --max-int8-mb (the app runs on a small
free CPU server). Within it, the seed with the best validation score is exported.

Writes training/outputs/selection.json (``ranked_runs`` best-first, used by export_onnx.py) and selection.md.
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE / 'outputs' / 'runs'
OUT = HERE / 'outputs'


def _mean_sd(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    return statistics.fmean(values), statistics.stdev(values) if len(values) > 1 else 0.0


def _fmt(values: list[float]) -> str:
    mean, sd = _mean_sd(values)
    return f'{100 * mean:.1f} ± {100 * sd:.1f}'


def collect(runs_dir: Path = RUNS) -> list[dict]:
    runs = []
    for path in sorted(runs_dir.glob('*/metrics.json')):
        metrics = json.loads(path.read_text(encoding='utf-8'))
        if metrics.get('smoke'):
            continue
        metrics['run_dir'] = str(path.parent)
        runs.append(metrics)
    return runs


def select(runs: list[dict], max_int8_mb: float) -> dict:
    by_backbone: dict[str, list[dict]] = defaultdict(list)
    for run in runs:
        by_backbone[run['backbone']].append(run)
    table = []
    for backbone, group in by_backbone.items():
        res = lambda name, key, sub='intent': [r['results'][name][sub][key] for r in group if name in r['results']]
        size = round(group[0]['encoder_parameters'] / 1e6 * 1.02, 1)  # int8 = ~1 byte per weight (+ a little)
        table.append({
            'backbone': backbone, 'seeds': len(group), 'est_int8_mb': size, 'fits': size <= max_int8_mb,
            'valid_score_mean': round(_mean_sd([r['valid_score'] for r in group])[0], 4),
            'valid_score': _fmt([r['valid_score'] for r in group]),
            'test_intent_acc': _fmt(res('test', 'accuracy')), 'test_slot_f1': _fmt(res('test', 'f1', 'slots')),
            'challenge_intent_acc': _fmt(res('challenge', 'accuracy')),
            'challenge_slot_f1': _fmt(res('challenge', 'f1', 'slots')),
            'real_user_intent_acc': _fmt(res('real_user', 'accuracy')) if res('real_user', 'accuracy') else '-',
            'train_minutes': round(statistics.fmean(r['train_minutes'] for r in group), 1),
            'runs': sorted(group, key=lambda r: -r['valid_score']),
        })
    table.sort(key=lambda row: (not row['fits'], -row['valid_score_mean']))
    ranked = [r['run_dir'] for row in table if row['fits'] for r in row['runs']]
    for row in table:
        row['runs'] = [r['run_dir'] for r in row['runs']]
    return {'max_int8_mb': max_int8_mb, 'chosen_backbone': table[0]['backbone'] if table and table[0]['fits'] else None,
            'ranked_runs': ranked, 'table': table}


def write(selection: dict, out_dir: Path = OUT) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'selection.json').write_text(json.dumps(selection, indent=2), encoding='utf-8')
    lines = ['# Model comparison (mean ± sd over seeds, %)', '',
             f"Chosen on validation score among models with an int8 size of at most {selection['max_int8_mb']} MB. "
             '(~int8 MB assumes every weight is compressed; the real size of the exported file is in '
             'export/studyflow-nlu/export_report.json.)', '',
             '| Backbone | Seeds | ~int8 MB | Valid score | Test intent acc | Test slot F1 | Challenge intent acc '
             '| Challenge slot F1 | Real-user intent acc | Minutes/run |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for row in selection['table']:
        mark = ' **(chosen)**' if row['backbone'] == selection['chosen_backbone'] else ('' if row['fits'] else ' (too big)')
        lines.append(f"| {row['backbone']}{mark} | {row['seeds']} | {row['est_int8_mb']} | {row['valid_score']} | "
                     f"{row['test_intent_acc']} | {row['test_slot_f1']} | {row['challenge_intent_acc']} | "
                     f"{row['challenge_slot_f1']} | {row['real_user_intent_acc']} | {row['train_minutes']} |")
    if selection['ranked_runs']:
        lines += ['', f"Run exported first: `{Path(selection['ranked_runs'][0]).name}`"]
    (out_dir / 'selection.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description='Choose the best trained model.')
    p.add_argument('--max-int8-mb', type=float, default=200.0)
    p.add_argument('--runs-dir', type=Path, default=RUNS)
    args = p.parse_args(argv)
    runs = collect(args.runs_dir)
    if not runs:
        raise SystemExit(f'No finished runs in {args.runs_dir} (each run writes metrics.json when it ends).')
    selection = select(runs, args.max_int8_mb)
    write(selection)
    print((OUT / 'selection.md').read_text(encoding='utf-8'))
    if not selection['ranked_runs']:
        raise SystemExit('No backbone fits the size limit; raise --max-int8-mb.')


if __name__ == '__main__':
    main()
