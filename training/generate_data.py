"""Generate the synthetic training data for the StudyFlow chatbot model (Malaysian student chat style).

    python -m training.generate_data                     # writes training/data/generated/*.jsonl + stats.json
    python -m training.generate_data --per-intent 600    # more examples per intent

How the data is made
* Every intent has 7-25 templates (``training/templates.py``) filled with Malaysian study-life vocabulary
  (``training/malaysia_lexicon.py``): course names, MPU subjects, FYP, Manglish, Malay date words and so on.
* Chat noise is added the way students type: lower case, short forms (tmr, asgmt, pls), particles (lah, ah, leh),
  openers (eh, bro), small typos and the odd emoji. Slot positions are tracked through every change.
* **Unseen-template test and validation sets:** about one template in five per intent is kept for ``test.jsonl``
  and about one of the rest in five (at least one) for ``valid.jsonl``; neither is used for training. So both
  measure new phrasings, not memorised ones, and the model is chosen on how well it generalises.
* Texts in the app's held-out evaluation sets (``evaluation/ai_scenarios.py``: INTENT_SET, CREATE_SET) and in the
  hand-written challenge set are removed from the training data.

All examples are synthetic (``"source": "synthetic-template"``). They contain no real people or personal data.
They are not a substitute for real student messages: collect a real-user test set as well (training/README.md).
"""
from __future__ import annotations

import argparse
import json
import random
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from src.nlu_labels import INTENT_NAMES, SCHEMA_VERSION
from training import malaysia_lexicon as lex
from training.templates import TEMPLATES

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / 'data' / 'generated'
CHALLENGE = HERE / 'data' / 'challenge_set.tsv'

_CHOICE = re.compile(r'\(([^()]*)\)')
_PLACEHOLDER = re.compile(r'\{([a-z0-9]+)\}')
SLOT_OF = {'task': 'TASK', 'task2': 'TASK', 'event': 'TASK', 'ref': 'TASK_REF', 'when': 'WHEN', 'range': 'WHEN',
           'today': 'WHEN', 'dur': 'DURATION', 'imp': 'IMPORTANCE', 'diff': 'DIFFICULTY', 'course': None}
TODAY = ('today', 'tonight', 'hari ni', 'malam ni', 'hari ini', 'this evening', 'this morning', 'tonite')
MALAY_WORDS = frozenset('''esok lusa minggu depan malam ni ini hari tolong nak tak dah siap belum boleh ada bila
    sempat kelas tugasan kuiz ujian jam pukul petang pagi isnin selasa rabu khamis jumaat sabtu ahad je sangat gila
    susah senang apa buat kena hantar lagi jadual simpan terima kasih penting sehari berapa patut untuk belajar
    lapang sibuk tukar ubah ke peperiksaan pembentangan laporan projek esei minit setengah sejam selamat khabar
    terjemah hujung mana dulu yang siapkan disember januari februari mac mei julai ogos oktober'''.split())
MANGLISH = frozenset('lah ah leh lor hor meh liao wei alamak aiyo settle dy alr tq tqvm izit har'.split())


def fill(name: str, rng: random.Random) -> str:
    if name in ('task', 'task2'):
        return lex.task_name(rng)
    return {'event': lex.event_name, 'ref': lex.task_ref, 'when': lex.due_when, 'range': lex.range_when,
            'today': lambda r: r.choice(TODAY), 'dur': lambda r: r.choice(lex.DURATIONS),
            'imp': lambda r: r.choice(lex.IMPORTANCE), 'diff': lambda r: r.choice(lex.DIFFICULTY),
            'course': lambda r: r.choice(lex.COURSES)}[name](rng)


def _short_forms(text: str, rng: random.Random, rate: float) -> str:
    for long, shorts in lex.SHORT_FORMS.items():
        pattern = re.compile(rf'(?<![\w#]){re.escape(long)}(?!\w)', re.IGNORECASE)
        text = pattern.sub(lambda m: rng.choice(shorts) if rng.random() < rate else m.group(0), text)
    return text


def _typo(text: str, rng: random.Random) -> str:
    words = [(m.start(), m.end()) for m in re.finditer(r'[A-Za-z]{4,}', text)]
    if not words:
        return text
    start, end = rng.choice(words)
    word = text[start:end]
    i = rng.randrange(1, len(word) - 1)
    kind = rng.random()
    if kind < 0.4:
        word = word[:i] + word[i + 1] + word[i] + word[i + 2:]          # swap two letters
    elif kind < 0.7:
        word = word[:i] + word[i + 1:]                                  # drop a letter
    else:
        word = word[:i] + word[i] + word[i:]                            # double a letter
    return text[:start] + word + text[end:]


def render(template: str, style: str, rng: random.Random) -> dict:
    """Fill one template; returns {'text', 'slots'} with exact character offsets."""
    while _CHOICE.search(template):
        template = _CHOICE.sub(lambda m: rng.choice(m.group(1).split('|')), template, count=1)
    segments: list[tuple[str, str | None]] = []           # (text, slot label or None)
    last = 0
    for m in _PLACEHOLDER.finditer(template):
        segments.append((template[last:m.start()], None))
        segments.append((fill(m.group(1), rng).strip(), SLOT_OF[m.group(1)]))
        last = m.end()
    segments.append((template[last:], None))

    noisy = []
    for text, label in segments:
        if label is None:
            text = _short_forms(text, rng, 0.35)
            if rng.random() < 0.05:
                text = _typo(text, rng)
        elif label in ('TASK', 'WHEN'):
            text = _short_forms(text, rng, 0.15)
            if label == 'TASK' and rng.random() < 0.03:
                text = _typo(text, rng)
        noisy.append((text, label))

    # chat style: opener, particle, emoji, ending punctuation
    body_end = noisy[-1][0]
    ending = ''
    if body_end.rstrip().endswith(('?', '!')):
        ending = body_end.rstrip()[-1]
        noisy[-1] = (body_end.rstrip()[:-1], None)
    if rng.random() < 0.12:
        noisy.insert(0, (rng.choice(lex.OPENERS) + rng.choice((', ', ' ')), None))
    if rng.random() < 0.25:
        particles = lex.PARTICLES_Q if style == 'q' else lex.PARTICLES_S
        noisy.append((' ' + rng.choice(particles), None))
    if style == 'q' and not ending and rng.random() < 0.35:
        ending = '?'
    if style == 's' and not ending and rng.random() < 0.1:
        ending = rng.choice(('.', '!'))
    noisy.append((ending, None))
    if rng.random() < 0.05:
        noisy.append((' ' + rng.choice(lex.EMOJI), None))

    # join, collapse spaces, keep each character's segment so spans survive
    chars, owner = [], []
    for index, (text, label) in enumerate(noisy):
        for ch in text:
            chars.append(ch)
            owner.append(index if label else -1)
    keep_chars, keep_owner = [], []
    for ch, who in zip(chars, owner):
        if ch.isspace():
            if not keep_chars or keep_chars[-1] == ' ':
                continue
            ch = ' '  # a space inside a slot stays part of it (slot values are stripped, so never at its edges)
        keep_chars.append(ch)
        keep_owner.append(who)
    while keep_chars and keep_chars[-1] == ' ':
        keep_chars.pop()
        keep_owner.pop()
    text = ''.join(keep_chars)
    roll = rng.random()
    if roll < 0.6:
        text = text.lower()
    elif text:
        text = text[0].upper() + text[1:]
    slots, i = [], 0
    while i < len(keep_owner):
        who = keep_owner[i]
        if who < 0:
            i += 1
            continue
        j = i
        while j < len(keep_owner) and keep_owner[j] == who:
            j += 1
        slots.append({'label': noisy[who][1], 'start': i, 'end': j, 'text': text[i:j]})
        i = j
    return {'text': text, 'slots': slots}


def normalise(text: str) -> str:
    return ' '.join(re.sub(r'[^\w#%]+', ' ', text.lower()).split())


def test_templates(intent: str, templates: tuple[str, ...]) -> set[int]:
    """About one template in five per intent is kept for the test set only (stable across edits)."""
    chosen = {i for i, t in enumerate(templates) if zlib.crc32(f'{intent}|{t}'.encode()) % 5 == 0}
    if not chosen:
        chosen = {len(templates) - 1}
    while len(templates) - len(chosen) < 3 and len(chosen) > 1:
        chosen.discard(max(chosen))
    return chosen


def valid_templates(intent: str, templates: tuple[str, ...], held_out: set[int]) -> set[int]:
    """About one of the remaining templates in five is kept for the validation set only (at least one).

    Validation must measure new phrasings like the test set does: when it used the training templates, every
    backbone scored ~99.6% and the choice of model was decided by noise (first Sunway HPC run, 7 Dec 2026).
    At least 4 templates per intent stay for training.
    """
    rest = [i for i in range(len(templates)) if i not in held_out]
    crc = {i: zlib.crc32(f'valid|{intent}|{templates[i]}'.encode()) for i in rest}
    chosen = {i for i in rest if crc[i] % 5 == 0} or {min(rest, key=crc.get)}
    while len(rest) - len(chosen) < 4 and len(chosen) > 1:
        chosen.discard(max(chosen))
    return chosen


def excluded_texts() -> set[str]:
    """Held-out texts that must never be trained on: the app's evaluation sets and the challenge set."""
    texts = set()
    try:
        from evaluation.ai_scenarios import CREATE_SET, INTENT_SET
        texts |= {normalise(q) for q, _ in INTENT_SET} | {normalise(c) for c, _ in CREATE_SET}
    except Exception as exc:  # the app's dependencies may be missing on the training machine
        print(f'note: could not read evaluation/ai_scenarios.py ({exc}); its sets are not excluded')
    if CHALLENGE.exists():
        from training.markup import read_tsv
        texts |= {normalise(row['text']) for row in read_tsv(CHALLENGE)}
    return texts


def generate(per_intent: int = 400, test_per_intent: int = 60, valid_share: float = 0.1,
             seed: int = 2026) -> dict[str, list[dict]]:
    """Three template-disjoint splits per intent: test and valid templates are never used for training.

    ``per_intent`` examples per intent go to train + valid (``valid_share`` of them to valid). Each intent and split
    has its own random stream, so editing one intent's templates does not change the other intents' data.
    """
    blocked = excluded_texts()
    splits: dict[str, list[dict]] = {'train': [], 'valid': [], 'test': []}
    n_valid = max(1, int(per_intent * valid_share))
    for intent in INTENT_NAMES:
        style, templates = TEMPLATES[intent]
        held_out = test_templates(intent, templates)
        for_valid = valid_templates(intent, templates, held_out)
        for_train = [i for i in range(len(templates)) if i not in held_out | for_valid]
        pools = {'test': (sorted(held_out), test_per_intent), 'valid': (sorted(for_valid), n_valid),
                 'train': (for_train, per_intent - n_valid)}
        taken: set[str] = set()
        for pool, (indices, target) in pools.items():
            rng = random.Random(zlib.crc32(f'{seed}|{intent}|{pool}'.encode()))
            made: dict[str, dict] = {}
            attempts = 0
            while len(made) < target and attempts < target * 12:
                attempts += 1
                index = rng.choice(indices)
                example = render(templates[index], style, rng)
                key = normalise(example['text'])
                if not key or key in blocked or key in taken or key in made:
                    continue
                made[key] = {'text': example['text'], 'intent': intent, 'slots': example['slots'],
                             'template': f'{intent}:{index}', 'source': 'synthetic-template'}
            taken |= made.keys()
            splits[pool].extend(made.values())
    rng = random.Random(seed)
    for name, rows in splits.items():
        rng.shuffle(rows)
        for number, row in enumerate(rows):
            row['id'] = f'{name}-{number:05d}'
    return splits


def stats(splits: dict[str, list[dict]]) -> dict:
    out = {'schema_version': SCHEMA_VERSION, 'splits': {}}
    for name, rows in splits.items():
        words = [set(re.findall(r"[a-z']+", r['text'].lower())) for r in rows]
        out['splits'][name] = {
            'examples': len(rows),
            'per_intent': dict(sorted(Counter(r['intent'] for r in rows).items())),
            'slots': dict(sorted(Counter(s['label'] for r in rows for s in r['slots']).items())),
            'with_malay_words_pct': round(100 * sum(bool(w & MALAY_WORDS) for w in words) / max(1, len(rows)), 1),
            'with_manglish_particles_pct': round(100 * sum(bool(w & MANGLISH) for w in words) / max(1, len(rows)),
                                                 1),
            'mean_words': round(sum(len(r['text'].split()) for r in rows) / max(1, len(rows)), 1),
        }
    return out


def write(splits: dict[str, list[dict]], out_dir: Path = OUT_DIR) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in splits.items():
        with open(out_dir / f'{name}.jsonl', 'w', encoding='utf-8', newline='\n') as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + '\n')
    summary = stats(splits)
    (out_dir / 'stats.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
    samples = defaultdict(list)
    for row in splits['train']:
        if len(samples[row['intent']]) < 6:
            samples[row['intent']].append(row['text'])
    lines = ['# Sample of the generated training messages (6 per intent)', '']
    for intent in INTENT_NAMES:
        lines.append(f'## {intent}')
        lines += [f'- {text}' for text in samples[intent]]
        lines.append('')
    (out_dir / 'SAMPLES.md').write_text('\n'.join(lines), encoding='utf-8')
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--per-intent', type=int, default=400, help='train+valid examples per intent')
    parser.add_argument('--test-per-intent', type=int, default=60)
    parser.add_argument('--seed', type=int, default=2026)
    parser.add_argument('--out', type=Path, default=OUT_DIR)
    args = parser.parse_args()
    summary = write(generate(args.per_intent, args.test_per_intent, seed=args.seed), args.out)
    for name, info in summary['splits'].items():
        print(f"{name:5s}: {info['examples']:5d} examples, Malay words in {info['with_malay_words_pct']}%, "
              f"Manglish particles in {info['with_manglish_particles_pct']}%")
    print(f'Wrote {args.out}')


if __name__ == '__main__':
    main()
