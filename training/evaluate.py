"""Score a model, or the app's current rule-based chatbot, on the evaluation sets.

    python -m training.evaluate --baseline                                   # current rules (before)
    python -m training.evaluate --run-dir training/outputs/runs/<run>        # trained PyTorch model
    python -m training.evaluate --onnx-dir training/outputs/export/studyflow-nlu   # exported model the app will use

Sets: test (unseen templates), challenge (hand-written), real_user (if data/private/real_user_messages.csv exists).
Writes eval_metrics.json, eval_report.md and errors_<set>.jsonl to --out.

The baseline runs the app's own pipeline (answer_question, offline mode, on a temporary database with sample tasks)
and maps its intent names to the new schema. It has no slot output, so only intent scores are given for it, and it
cannot produce small_talk or save_blocks (saving is a button in the app) - the report also gives its accuracy on
the intents it does support, so the comparison is fair.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from src.nlu_labels import INTENT_NAMES, RULE_INTENT_TO_SCHEMA
from training.data_io import eval_sets
from training.metrics import errors, evaluate_rows

HERE = Path(__file__).resolve().parent
BASELINE_UNSUPPORTED = frozenset({'small_talk', 'save_blocks'})
NOW = datetime(2026, 12, 7, 8, 0)


# ------------------------------------------------------------------------------------------------ predictors
def baseline_predict(texts) -> list[dict]:
    """Intent predicted by the existing rule-based chatbot for each text."""
    from evaluation.common import at, temp_db
    from src.chatbot_service import answer_question
    from src.task_service import create_task

    out = []
    with temp_db('studyflow_nlu_baseline_') as db:
        for title, days, category in (('Accounting quiz', 2, 'Exam'), ('Microeconomics tutorial 3', 3, 'Assignment'),
                                      ('FYP proposal', 9, 'Project'), ('Calculus midterm', 6, 'Exam'),
                                      ('Marketing report', 4, 'Assignment')):
            create_task(title=title, category=category, deadline=at(days, 23, 59), estimated_minutes=120,
                        importance=3, difficulty=3, status='Not started', now=NOW, path=db)
        for text in texts:
            try:
                result = answer_question(text[:500] or '?', now=NOW, path=db, log=False)
            except ValueError:
                out.append({'text': text, 'intent': 'out_of_scope', 'slots': []})
                continue
            intent = result['intent']
            proposal = result.get('proposal') or {}
            if intent == 'set_status' and proposal.get('status') and proposal['status'] != 'Completed':
                intent = 'mark_not_started'
            intent = RULE_INTENT_TO_SCHEMA.get(intent, intent)
            out.append({'text': text, 'intent': intent if intent in INTENT_NAMES else 'out_of_scope', 'slots': []})
    return out


def torch_predictor(run_dir: Path):
    import torch

    from training import joint_model as jm
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    model_dir = run_dir / 'model' if (run_dir / 'model' / 'meta.json').exists() else run_dir
    model, tokenizer, meta = jm.load(model_dir, device)
    return lambda texts: jm.predict(model, tokenizer, texts, max_length=meta['max_length'], device=device)


def onnx_predictor(onnx_dir: Path):
    from src.nlu_model import NLUModel
    return NLUModel(onnx_dir).predict


# ------------------------------------------------------------------------------------------------ report
def _pct(x) -> str:
    return '-' if x is None else f'{100 * x:.1f}%'


def write_report(results: dict, path: Path, title: str, *, note: str = '') -> None:
    lines = [f'# Evaluation: {title}', '']
    if note:
        lines += [note, '']
    lines += ['| Set | Messages | Intent accuracy | Intent macro-F1 | Slot F1 | Whole message right |',
              '|---|---:|---:|---:|---:|---:|']
    for name, rep in results.items():
        lines.append(f"| {name} | {rep['intent']['n']} | {_pct(rep['intent']['accuracy'])} | "
                     f"{_pct(rep['intent']['macro_f1'])} | {_pct(rep.get('slots', {}).get('f1'))} | "
                     f"{_pct(rep.get('frame_accuracy'))} |")
        if 'supported_only' in rep:
            sub = rep['supported_only']
            lines.append(f"| {name} (intents the rules support) | {sub['n']} | {_pct(sub['accuracy'])} | "
                         f"{_pct(sub['macro_f1'])} | - | - |")
    for name, rep in results.items():
        lines += ['', f'## {name}: per intent', '', '| Intent | Precision | Recall | F1 | Messages |',
                  '|---|---:|---:|---:|---:|']
        for intent, s in rep['intent']['per_intent'].items():
            if s['support']:
                lines.append(f"| {intent} | {_pct(s['precision'])} | {_pct(s['recall'])} | {_pct(s['f1'])} | "
                             f"{s['support']} |")
        if rep.get('slots', {}).get('per_slot'):
            lines += ['', '| Slot | Precision | Recall | F1 | Spans |', '|---|---:|---:|---:|---:|']
            for label, s in rep['slots']['per_slot'].items():
                lines.append(f"| {label} | {_pct(s['precision'])} | {_pct(s['recall'])} | {_pct(s['f1'])} | "
                             f"{s['support']} |")
        top = rep['intent']['confusions'][:8]
        if top:
            lines += ['', 'Most common mix-ups (gold -> predicted): '
                      + '; '.join(f"{c['gold']} -> {c['pred']} ({c['count']})" for c in top)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run(predict, out_dir: Path, title: str, *, with_slots: bool = True, baseline: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, rows in eval_sets().items():
        predictions = predict([r['text'] for r in rows])
        rep = evaluate_rows(rows, predictions, INTENT_NAMES, with_slots=with_slots)
        if baseline:
            keep = [i for i, r in enumerate(rows) if r['intent'] not in BASELINE_UNSUPPORTED]
            sub = evaluate_rows([rows[i] for i in keep], [predictions[i] for i in keep],
                                [n for n in INTENT_NAMES if n not in BASELINE_UNSUPPORTED], with_slots=False)
            rep['supported_only'] = {k: sub['intent'][k] for k in ('n', 'accuracy', 'macro_f1')}
        results[name] = rep
        with open(out_dir / f'errors_{name}.jsonl', 'w', encoding='utf-8') as handle:
            for item in errors(rows, predictions):
                handle.write(json.dumps(item, ensure_ascii=False) + '\n')
    (out_dir / 'eval_metrics.json').write_text(json.dumps({'title': title, 'results': results}, indent=2),
                                               encoding='utf-8')
    note = ('Rule-based chatbot of the current app (no slot output). It has no small_talk or save_blocks intent, '
            'so its accuracy on the intents it supports is shown as well.') if baseline else ''
    write_report(results, out_dir / 'eval_report.md', title, note=note)
    for name, rep in results.items():
        print(f"{name:10s} intent acc {_pct(rep['intent']['accuracy'])}  macro-F1 {_pct(rep['intent']['macro_f1'])}"
              f"  slot F1 {_pct(rep.get('slots', {}).get('f1'))}")
    print(f'Report: {out_dir / "eval_report.md"}')
    return results


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description='Evaluate the StudyFlow language model or the rule-based baseline.')
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--baseline', action='store_true', help='the current rule-based chatbot')
    group.add_argument('--run-dir', type=Path, help='a training run folder (PyTorch)')
    group.add_argument('--onnx-dir', type=Path, help='an exported ONNX model folder')
    p.add_argument('--out', type=Path, help='where to write the report')
    args = p.parse_args(argv)
    if args.baseline:
        run(baseline_predict, args.out or HERE / 'outputs' / 'baseline', 'rule-based chatbot (current app)',
            with_slots=False, baseline=True)
    elif args.run_dir:
        run(torch_predictor(args.run_dir), args.out or args.run_dir / 'eval', f'PyTorch model {args.run_dir.name}')
    else:
        run(onnx_predictor(args.onnx_dir), args.out or args.onnx_dir / 'eval', f'ONNX model {args.onnx_dir.name}')


if __name__ == '__main__':
    main()
