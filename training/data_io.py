"""Load the training and evaluation sets (pure Python).

Evaluation sets, from easiest to most honest:
* ``test``       - synthetic messages from templates never used in training (data/generated/test.jsonl)
* ``challenge``  - hand-written messages with different wording (data/challenge_set.tsv)
* ``real_user``  - real messages from students, collected with consent (data/private/real_user_messages.csv,
                   git-ignored; see README.md). Only this set shows how the model does with real students.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from training.markup import example, read_tsv

HERE = Path(__file__).resolve().parent
GENERATED = HERE / 'data' / 'generated'
CHALLENGE = HERE / 'data' / 'challenge_set.tsv'
REAL_USER = HERE / 'data' / 'private' / 'real_user_messages.csv'


def load_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_split(name: str, data_dir: str | Path = GENERATED) -> list[dict]:
    path = Path(data_dir) / f'{name}.jsonl'
    if not path.exists():
        raise FileNotFoundError(f'{path} not found - run "python -m training.generate_data" first.')
    return load_jsonl(path)


def load_real_user(path: str | Path = REAL_USER) -> list[dict]:
    """CSV with columns ``id,intent,message`` (message uses the [text](LABEL) markup). Rows without an intent
    (not labelled yet) and the template's EXAMPLE rows are skipped."""
    rows = []
    with open(path, encoding='utf-8-sig', newline='') as handle:
        for number, record in enumerate(csv.DictReader(handle), 2):
            intent, message = (record.get('intent') or '').strip(), (record.get('message') or '').strip()
            if not intent or not message or (record.get('id') or '').upper().startswith('EXAMPLE'):
                continue
            try:
                rows.append(example(message, intent, id=record.get('id') or f'row{number}'))
            except ValueError as exc:
                raise ValueError(f'{path}, line {number}: {exc}') from None
    return rows


def load_extra(path: str | Path) -> list[dict]:
    """Extra labelled training data: .jsonl (generator format) or .tsv (intent<TAB>markup)."""
    path = Path(path)
    return load_jsonl(path) if path.suffix == '.jsonl' else read_tsv(path)


def eval_sets(data_dir: str | Path = GENERATED, real_user: str | Path | None = REAL_USER) -> dict[str, list[dict]]:
    sets = {'test': load_split('test', data_dir), 'challenge': read_tsv(CHALLENGE)}
    if real_user and Path(real_user).exists():
        rows = load_real_user(real_user)
        if rows:
            sets['real_user'] = rows
    return sets
