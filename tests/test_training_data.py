"""Checks of the chatbot-model training kit that need no GPU or PyTorch: data generator, labels, metrics, selection."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.nlu_labels import BIO_LABELS, INTENT_NAMES, SLOT_NAMES, decode_spans, token_tags
from training import generate_data as gd
from training.data_io import CHALLENGE, load_real_user
from training.markup import example, parse, read_tsv, render
from training.metrics import evaluate_rows, intent_report, selection_score, span_report
from training.select_best import select
from training.templates import TEMPLATES

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def splits():
    return gd.generate(per_intent=40, test_per_intent=12, seed=7)


def _spans(row):
    return {(s['label'], s['start'], s['end']) for s in row['slots']}


def test_label_schema_is_consistent():
    assert len(INTENT_NAMES) == len(set(INTENT_NAMES)) == 23
    assert set(TEMPLATES) == set(INTENT_NAMES)
    assert BIO_LABELS[0] == 'O' and len(BIO_LABELS) == 1 + 2 * len(SLOT_NAMES)


def test_generator_is_deterministic():
    a = gd.generate(per_intent=15, test_per_intent=5, seed=3)
    b = gd.generate(per_intent=15, test_per_intent=5, seed=3)
    assert a == b


def test_every_split_covers_every_intent(splits):
    for name, rows in splits.items():
        assert {r['intent'] for r in rows} == set(INTENT_NAMES), name
        assert all(r['source'] == 'synthetic-template' for r in rows)


def test_slot_spans_are_exact_whole_phrases(splits):
    for rows in splits.values():
        for row in rows:
            ordered = sorted(row['slots'], key=lambda s: s['start'])
            for span in ordered:
                assert span['label'] in SLOT_NAMES
                assert row['text'][span['start']:span['end']] == span['text'] == span['text'].strip() != ''
            for a, b in zip(ordered, ordered[1:]):
                assert a['end'] <= b['start'], row  # no overlaps
                # a slot must not be cut into one span per word
                assert not (a['label'] == b['label'] and not row['text'][a['end']:b['start']].strip()), row


def test_splits_use_disjoint_templates_and_no_text_leaks(splits):
    templates = {name: {r['template'] for r in rows} for name, rows in splits.items()}
    assert not templates['train'] & templates['valid']        # validation = unseen phrasings (since 7 Dec 2026)
    assert not templates['train'] & templates['test']
    assert not templates['valid'] & templates['test']
    texts = {name: {gd.normalise(r['text']) for r in rows} for name, rows in splits.items()}
    assert not texts['train'] & texts['valid'] and not texts['train'] & texts['test']
    assert not texts['valid'] & texts['test']
    assert not (texts['train'] | texts['valid']) & gd.excluded_texts()   # app evaluation + challenge sets


def test_every_intent_keeps_enough_training_templates():
    for intent, (style, templates) in TEMPLATES.items():
        held_out = gd.test_templates(intent, templates)
        for_valid = gd.valid_templates(intent, templates, held_out)
        assert style in ('q', 's')
        assert held_out and for_valid and not held_out & for_valid, intent
        assert len(templates) - len(held_out) - len(for_valid) >= 4, intent


def test_generated_text_has_no_personal_data(splits):
    pattern = re.compile(r'@\w|https?://|www\.|\b01\d[- ]?\d{3,4}[- ]?\d{4}\b|\b\d{6}-\d{2}-\d{4}\b')
    for rows in splits.values():
        assert not [r['text'] for r in rows if pattern.search(r['text'])]


def test_data_reflects_malaysian_student_language(splits):
    words = [set(re.findall(r"[a-z']+", r['text'].lower())) for r in splits['train']]
    malay = sum(bool(w & gd.MALAY_WORDS) for w in words) / len(words)
    manglish = sum(bool(w & gd.MANGLISH) for w in words) / len(words)
    assert 0.12 < malay < 0.5 and 0.1 < manglish < 0.4


def test_markup_round_trip_and_errors():
    text, spans = parse('add [Accounting quiz](TASK) due [esok 8 malam](WHEN) pls')
    assert text == 'add Accounting quiz due esok 8 malam pls'
    assert [(s['label'], s['text']) for s in spans] == [('TASK', 'Accounting quiz'), ('WHEN', 'esok 8 malam')]
    assert render(text, spans) == 'add [Accounting quiz](TASK) due [esok 8 malam](WHEN) pls'
    with pytest.raises(ValueError):
        parse('add [quiz](COURSE)')
    with pytest.raises(ValueError):
        example('hello', 'chit_chat')


def test_challenge_set_is_labelled_for_every_intent():
    rows = read_tsv(CHALLENGE)
    assert len(rows) >= 100 and {r['intent'] for r in rows} == set(INTENT_NAMES)


def test_real_user_template_rows_are_never_loaded():
    assert load_real_user(ROOT / 'training' / 'data' / 'real_user_messages_TEMPLATE.csv') == []


def test_bio_tags_round_trip_with_subword_offsets():
    text = 'tolong add Accounting quiz due esok 8 malam'
    spans = [{'label': 'TASK', 'start': 11, 'end': 26}, {'label': 'WHEN', 'start': 31, 'end': 43}]
    # [CLS], words split into sub-words (offsets with a leading space, like sentencepiece), an empty token, [SEP]
    offsets = [(0, 0), (0, 6), (6, 10), (10, 14), (14, 21), (21, 26), (26, 30), (30, 35), (35, 35), (35, 37),
               (37, 43), (0, 0)]
    tags = token_tags(text, offsets, spans)
    assert tags == [None, 'O', 'O', 'B-TASK', 'I-TASK', 'I-TASK', 'O', 'B-WHEN', None, 'I-WHEN', 'I-WHEN', None]
    assert [(s['label'], s['text']) for s in decode_spans(text, offsets, tags)] == [
        ('TASK', 'Accounting quiz'), ('WHEN', 'esok 8 malam')]
    # an I- tag without a B- still starts a span; a new B- starts a second span
    assert [s['text'] for s in decode_spans('a b c', [(0, 1), (1, 3), (3, 5)], ['I-TASK', 'B-TASK', 'O'])] == ['a', 'b']


def test_metrics_on_a_small_example():
    report = intent_report(['a', 'a', 'b', 'c'], ['a', 'b', 'b', 'c'], ['a', 'b', 'c'])
    assert report['accuracy'] == 0.75
    assert report['per_intent']['a'] == {'precision': 1.0, 'recall': 0.5, 'f1': 0.6667, 'support': 2}
    assert report['confusions'] == [{'gold': 'a', 'pred': 'b', 'count': 1}]
    gold = [[{'label': 'TASK', 'start': 0, 'end': 4}], [{'label': 'WHEN', 'start': 5, 'end': 9}]]
    pred = [[{'label': 'TASK', 'start': 0, 'end': 4}], [{'label': 'WHEN', 'start': 5, 'end': 8}]]
    spans = span_report(gold, pred)
    assert (spans['precision'], spans['recall'], spans['f1']) == (0.5, 0.5, 0.5)
    rows = [{'text': 'x', 'intent': 'a', 'slots': gold[0]}, {'text': 'y', 'intent': 'b', 'slots': gold[1]}]
    preds = [{'intent': 'a', 'slots': pred[0]}, {'intent': 'b', 'slots': pred[1]}]
    full = evaluate_rows(rows, preds, ['a', 'b'])
    assert full['frame_accuracy'] == 0.5 and selection_score(full) == 0.75


def test_select_best_uses_validation_and_size_limit():
    def run(backbone, seed, valid, params):
        result = {'intent': {'accuracy': 0.9, 'macro_f1': 0.9}, 'slots': {'f1': 0.8}}
        return {'backbone': backbone, 'seed': seed, 'valid_score': valid, 'encoder_parameters': params,
                'train_minutes': 5, 'results': {'test': result, 'challenge': result}, 'run_dir': f'{backbone}-{seed}'}
    runs = [run('small', 1, 0.90, 118e6), run('small', 2, 0.92, 118e6), run('big', 1, 0.97, 278e6),
            run('mid', 1, 0.85, 134e6)]
    selection = select(runs, max_int8_mb=200)
    assert selection['chosen_backbone'] == 'small'           # 'big' scores higher but does not fit
    assert selection['ranked_runs'][:2] == ['small-2', 'small-1']
    assert 'big-1' not in selection['ranked_runs']


def test_hpc_scripts_use_unix_line_endings():
    for path in (ROOT / 'training' / 'hpc').iterdir():
        assert b'\r\n' not in path.read_bytes(), path.name


def test_export_skips_runs_over_the_app_size_limit(tmp_path, monkeypatch, capsys):
    """7 Dec 2026: DistilBERT only exported safely at 263 MB, over the 200 MB limit; the next run must be used."""
    from training import export_onnx
    selection = tmp_path / 'selection.json'
    selection.write_text(json.dumps({'max_int8_mb': 200.0, 'ranked_runs': ['runs/big', 'runs/small']}),
                         encoding='utf-8')
    sizes = {'big': 262.6, 'small': 118.4}
    tried = []

    def fake_export(run_dir, out_dir, **_):
        tried.append(run_dir.name)
        return {'passed': True, 'model_mb': sizes[run_dir.name], 'compression': 'int8', 'intent_agreement': 0.99}
    monkeypatch.setattr(export_onnx, 'SELECTION', selection)
    monkeypatch.setattr(export_onnx, 'export_run', fake_export)
    export_onnx.main(['--out', str(tmp_path / 'export')])
    assert tried == ['big', 'small'] and '118.4 MB' in capsys.readouterr().out
    sizes['small'] = 250.0
    tried.clear()
    with pytest.raises(SystemExit):
        export_onnx.main(['--out', str(tmp_path / 'export')])
