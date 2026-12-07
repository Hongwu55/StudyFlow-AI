"""Read and write labelled messages in a simple markup: ``add [Accounting quiz](TASK) due [esok 8pm](WHEN)``.

Used for the hand-written challenge set and for the real-user test set, so that people can label messages in a
spreadsheet without counting character positions.
"""
from __future__ import annotations

import re

from src.nlu_labels import INTENT_NAMES, SLOT_NAMES

_SPAN = re.compile(r'\[([^\[\]]+)\]\(([A-Z_]+)\)')


def parse(markup: str) -> tuple[str, list[dict]]:
    """Return the plain text and its slot spans (start/end are character offsets in the plain text)."""
    text, spans, last = [], [], 0
    length = 0
    for m in _SPAN.finditer(markup):
        before = markup[last:m.start()]
        text.append(before)
        length += len(before)
        value, label = m.group(1), m.group(2)
        if label not in SLOT_NAMES:
            raise ValueError(f'Unknown slot label {label!r} in: {markup}')
        spans.append({'label': label, 'start': length, 'end': length + len(value), 'text': value})
        text.append(value)
        length += len(value)
        last = m.end()
    text.append(markup[last:])
    plain = ''.join(text)
    if '[' in plain and '](' in plain:
        raise ValueError(f'Unclosed slot markup in: {markup}')
    return plain, spans


def render(text: str, spans: list[dict]) -> str:
    out, last = [], 0
    for span in sorted(spans, key=lambda s: s['start']):
        out.append(text[last:span['start']])
        out.append(f"[{text[span['start']:span['end']]}]({span['label']})")
        last = span['end']
    out.append(text[last:])
    return ''.join(out)


def example(markup: str, intent: str, **extra) -> dict:
    if intent not in INTENT_NAMES:
        raise ValueError(f'Unknown intent {intent!r} for: {markup}')
    text, spans = parse(markup)
    return {'text': text, 'intent': intent, 'slots': spans, **extra}


def read_tsv(path) -> list[dict]:
    """Lines ``intent<TAB>markup``; blank lines and lines starting with # are skipped."""
    rows = []
    with open(path, encoding='utf-8') as handle:
        for number, line in enumerate(handle, 1):
            line = line.rstrip('\n')
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            intent, _, markup = line.partition('\t')
            rows.append(example(markup.strip(), intent.strip(), line=number))
    return rows
