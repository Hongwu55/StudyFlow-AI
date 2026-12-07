"""Evaluation metrics for the intent + slot model (pure Python, no numpy/torch needed).

* Intent: accuracy, macro-F1 (every intent counts equally), per-intent precision/recall/F1, confusion counts.
* Slots: exact-match span F1 (label, start and end must all be right), overall and per slot label.
* Frame accuracy: intent right AND every slot exactly right - the share of messages the app would fully understand.

``selection_score`` (0.5 x intent macro-F1 + 0.5 x slot F1 on the validation set) picks the best epoch and model.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable, Mapping, Sequence


def _prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {'precision': round(precision, 4), 'recall': round(recall, 4), 'f1': round(f1, 4), 'support': tp + fn}


def intent_report(gold: Sequence[str], pred: Sequence[str], labels: Iterable[str] | None = None) -> dict:
    if len(gold) != len(pred):
        raise ValueError('gold and pred must have the same length')
    labels = list(labels) if labels is not None else sorted(set(gold))
    pairs = Counter(zip(gold, pred))
    per = {}
    for label in labels:
        tp = pairs[(label, label)]
        fp = sum(n for (g, p), n in pairs.items() if p == label and g != label)
        fn = sum(n for (g, p), n in pairs.items() if g == label and p != label)
        per[label] = _prf(tp, fp, fn)
    present = [label for label in labels if per[label]['support']]  # macro over intents that occur in gold
    confusion = [{'gold': g, 'pred': p, 'count': n} for (g, p), n in pairs.most_common() if g != p]
    return {
        'n': len(gold),
        'accuracy': round(sum(g == p for g, p in zip(gold, pred)) / len(gold), 4) if gold else 0.0,
        'macro_f1': round(sum(per[label]['f1'] for label in present) / len(present), 4) if present else 0.0,
        'per_intent': per,
        'confusions': confusion,
    }


def _span_set(spans: Iterable[Mapping]) -> set[tuple[str, int, int]]:
    return {(s['label'], int(s['start']), int(s['end'])) for s in spans}


def span_report(gold: Sequence[Sequence[Mapping]], pred: Sequence[Sequence[Mapping]]) -> dict:
    """Exact-match span scores. ``gold``/``pred``: one list of {label, start, end} per message."""
    if len(gold) != len(pred):
        raise ValueError('gold and pred must have the same length')
    counts: dict[str, Counter] = defaultdict(Counter)
    for g_spans, p_spans in zip(gold, pred):
        g, p = _span_set(g_spans), _span_set(p_spans)
        for label, *_ in g & p:
            counts[label]['tp'] += 1
        for label, *_ in p - g:
            counts[label]['fp'] += 1
        for label, *_ in g - p:
            counts[label]['fn'] += 1
    total = Counter()
    for c in counts.values():
        total.update(c)
    overall = _prf(total['tp'], total['fp'], total['fn'])
    return {**overall, 'per_slot': {label: _prf(c['tp'], c['fp'], c['fn']) for label, c in sorted(counts.items())}}


def frame_accuracy(gold_rows: Sequence[Mapping], pred_rows: Sequence[Mapping]) -> float:
    ok = sum(g['intent'] == p['intent'] and _span_set(g['slots']) == _span_set(p['slots'])
             for g, p in zip(gold_rows, pred_rows))
    return round(ok / len(gold_rows), 4) if gold_rows else 0.0


def evaluate_rows(gold_rows: Sequence[Mapping], pred_rows: Sequence[Mapping], labels: Iterable[str] | None = None,
                  *, with_slots: bool = True) -> dict:
    """Full report for one dataset. Rows have ``intent`` and ``slots``."""
    out = {'intent': intent_report([g['intent'] for g in gold_rows], [p['intent'] for p in pred_rows], labels)}
    if with_slots:
        out['slots'] = span_report([g['slots'] for g in gold_rows], [p['slots'] for p in pred_rows])
        out['frame_accuracy'] = frame_accuracy(gold_rows, pred_rows)
    return out


def selection_score(report: Mapping) -> float:
    slot_f1 = report.get('slots', {}).get('f1', 0.0)
    return round(0.5 * report['intent']['macro_f1'] + 0.5 * slot_f1, 4)


def errors(gold_rows: Sequence[Mapping], pred_rows: Sequence[Mapping], limit: int = 200) -> list[dict]:
    """Messages the model got wrong, for error analysis in the report."""
    out = []
    for g, p in zip(gold_rows, pred_rows):
        if g['intent'] != p['intent'] or _span_set(g['slots']) != _span_set(p['slots']):
            out.append({'text': g['text'], 'gold_intent': g['intent'], 'pred_intent': p['intent'],
                        'confidence': p.get('confidence'),
                        'gold_slots': [f"{s['label']}={g['text'][s['start']:s['end']]}" for s in g['slots']],
                        'pred_slots': [f"{s['label']}={g['text'][s['start']:s['end']]}" for s in p['slots']]})
            if len(out) >= limit:
                break
    return out
