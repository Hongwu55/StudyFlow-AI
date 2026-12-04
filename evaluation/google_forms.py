"""Import the CSV exports of the two Google Forms (Survey_Forms/create_forms.gs).

    python -m evaluation.google_forms evaluation   --input "StudyFlow AI_ user evaluation (responses).csv"
    python -m evaluation.google_forms requirements --input "StudyFlow AI_ requirement survey (responses).csv"

evaluation   -> data/user_evaluation_responses.csv (the columns of data/user_evaluation_template.csv, read by
                analyze_user_survey and NFT02) and docs/evidence/user_evaluation_details.json (per-task success,
                AI-feature ratings, confidence before/after, participant profile).
requirements -> docs/evidence/requirement_survey_summary.json (profile, problem and feature-importance ratings,
                preferences).
Free-text answers are written to data/*_open_answers.csv for your own thematic analysis. data/ files with
responses are git-ignored. Only people who agreed to take part are counted. Nothing is invented: an empty or
unrecognised file stops with an error.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SUS_KEYS = ('use this system frequently', 'unnecessarily complex', 'system was easy to use',
            'support of a technical person', 'well integrated', 'too much inconsistency',
            'learn to use this system very quickly', 'very cumbersome', 'very confident using the system',
            'learn a lot of things')
EFFECTIVENESS_KEYS = {
    'E1 priority recommendations helped': 'priority recommendations helped',
    'E2 schedule realistic': 'schedule was realistic',
    'E3 reminders would help': 'reminders would help',
    'E4 chatbot accurate and useful': 'chatbot answers were accurate',
    'E5 understood recommendations (clarity)': 'understood why the system',
    'E6 would trust recommendations': 'trust the recommendations',
    'E7 confidence after use': 'after using studyflow ai',
    'E8 overall usefulness': 'overall, studyflow ai would be useful',
}
CONFIDENCE_BEFORE = 'before using studyflow ai'
EVAL_OPEN = ('most useful', 'most confusing', 'one improvement', 'disagree with any recommendation',
             'questions you would ask')
REQ_PROBLEMS = {
    'P1 miss deadlines / last minute': 'miss deadlines',
    'P2 hard to decide what first': 'hard to decide which task',
    'P3 planning takes time and effort': 'planning when to study takes',
    'P4 underestimate task duration': 'underestimate how long',
    'P5 ignore or forget reminders': 'ignore or forget the reminders',
    'P6 tools do not adapt': 'do not adapt to my habits',
}
REQ_FEATURES = {
    'FR1 task management': 'adding, editing and tracking tasks',
    'FR2 explained priority ranking': 'automatic priority ranking',
    'FR3 adaptive reminders': 'reminders that adapt',
    'FR4 schedule suggestions': 'study-schedule suggestions',
    'FR5 chatbot': 'a chatbot that answers',
    'FR6 weekly calendar': 'weekly calendar',
    'Insights': 'progress insights',
    'Privacy (local data)': 'keeping my data on my own device',
}
REQ_ATTITUDES = {
    'trust explained recommendations': 'trust a task priority recommendation',
    'comfortable with online AI reading tasks': 'comfortable letting an online ai service',
    'would use during semester': 'would use an app like this',
}
REQ_OPEN = ('biggest challenge', 'feature you would want')


def norm(text: str) -> str:
    return re.sub(r'\s+', ' ', text.replace('’', "'")).strip().lower()


def find_column(headers: list[str], key: str, required: bool = True) -> str | None:
    hits = [h for h in headers if key in norm(h)]
    if len(hits) > 1:
        raise ValueError(f'More than one column matches "{key}": {hits}')
    if not hits and required:
        raise ValueError(f'No column matches "{key}". Was the question deleted or reworded?')
    return hits[0] if hits else None


def read_rows(path: Path) -> tuple[list[str], list[dict]]:
    if not path.is_file():
        raise ValueError(f'Input file not found: {path}')
    with path.open('r', encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        headers = list(reader.fieldnames or [])
        rows = list(reader)
    consent = find_column(headers, 'agree to take part')
    rows = [r for r in rows if norm(r.get(consent, '')).startswith('yes')]
    if not rows:
        raise ValueError('No consenting responses in the file.')
    return headers, rows


def rating(row: dict, column: str) -> int | None:
    raw = str(row.get(column) or '').strip()
    if not raw:
        return None
    value = int(float(raw))
    if not 1 <= value <= 5:
        raise ValueError(f'Rating out of range in "{column}": {raw}')
    return value


def describe(values: list[float]) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return {'n': 0}
    out = {'n': len(values), 'mean': round(statistics.fmean(values), 2), 'median': statistics.median(values),
           'min': min(values), 'max': max(values)}
    out['sd'] = round(statistics.stdev(values), 2) if len(values) > 1 else 0.0
    out['agree_pct'] = round(100 * sum(v >= 4 for v in values) / len(values), 1)
    return out


def counts(rows: list[dict], column: str | None, multi: bool = False) -> dict:
    if column is None:
        return {}
    counter: Counter = Counter()
    for row in rows:
        raw = str(row.get(column) or '').strip()
        if not raw:
            continue
        for part in (re.split(r',\s+(?=[A-Z0-9])', raw) if multi else [raw]):
            counter[part.strip()] += 1
    return dict(counter.most_common())


def write_open_answers(rows: list[dict], headers: list[str], keys: tuple[str, ...], out: Path) -> int:
    columns = [c for c in (find_column(headers, k, required=False) for k in keys) if c]
    out.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with out.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(['participant_code', 'question', 'answer'])
        for i, row in enumerate(rows, 1):
            for column in columns:
                answer = str(row.get(column) or '').strip()
                if answer:
                    writer.writerow([f'P{i:02d}', column, answer])
                    written += 1
    return written


def import_evaluation(path: Path, out_csv: Path, out_json: Path, open_csv: Path) -> dict:
    headers, rows = read_rows(path)
    sus_cols = [find_column(headers, k) for k in SUS_KEYS]
    task_cols = sorted((h for h in headers if re.match(r'\s*task\s*\d', h, re.I)),
                       key=lambda h: int(re.search(r'\d', h).group()))
    if len(task_cols) != 8:
        raise ValueError(f'Expected 8 task questions, found {len(task_cols)}.')
    eff_cols = {name: find_column(headers, key) for name, key in EFFECTIVENESS_KEYS.items()}
    before_col = find_column(headers, CONFIDENCE_BEFORE)
    minutes_col = find_column(headers, 'how many minutes', required=False)
    template = (ROOT / 'data' / 'user_evaluation_template.csv').read_text(encoding='utf-8').splitlines()[0].split(',')
    out_rows, task_success, minutes = [], {f'T{i}': [] for i in range(1, 9)}, []
    for i, row in enumerate(rows, 1):
        sus = [rating(row, c) for c in sus_cols]
        if any(v is None for v in sus):
            raise ValueError(f'Response {i} has an unanswered SUS item.')
        done = []
        for t, column in enumerate(task_cols, 1):
            ok = norm(row.get(column, '')).startswith('completed')
            task_success[f'T{t}'].append(ok)
            done.append(ok)
        if minutes_col and str(row.get(minutes_col) or '').strip():
            minutes.append(float(row[minutes_col]))
        out_rows.append({
            'participant_code': f'P{i:02d}', **{f'SUS{k}': sus[k - 1] for k in range(1, 11)},
            'task_success_pct': round(100 * sum(done) / 8, 1),
            'usefulness_1to5': rating(row, eff_cols['E8 overall usefulness']) or '',
            'confidence_before_1to5': rating(row, before_col) or '',
            'confidence_after_1to5': rating(row, eff_cols['E7 confidence after use']) or '',
            'feedback': '',
        })
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=template)
        writer.writeheader()
        writer.writerows(out_rows)
    pairs = [(rating(r, before_col), rating(r, eff_cols['E7 confidence after use'])) for r in rows]
    pairs = [(b, a) for b, a in pairs if b is not None and a is not None]
    details = {
        'participants': len(rows),
        'profile': {'year_of_study': counts(rows, find_column(headers, 'year of study', False)),
                    'programme_area': counts(rows, find_column(headers, 'programme area', False)),
                    'current_tools': counts(rows, find_column(headers, 'tools do you currently use', False), True)},
        'task_success_pct': {t: round(100 * sum(v) / len(v), 1) for t, v in task_success.items()},
        'task_outcomes': {f'T{t}': counts(rows, c) for t, c in enumerate(task_cols, 1)},
        'total_task_minutes': describe(minutes) if minutes else {'n': 0},
        'ai_feature_ratings_1to5': {name: describe([rating(r, c) for r in rows]) for name, c in eff_cols.items()},
        'confidence': {'before': describe([b for b, _ in pairs]), 'after': describe([a for _, a in pairs]),
                       'mean_paired_change': round(statistics.fmean(a - b for b, a in pairs), 2) if pairs else None,
                       'improved_pct': round(100 * sum(a > b for b, a in pairs) / len(pairs), 1) if pairs else None},
        'open_answers_written': write_open_answers(rows, headers, EVAL_OPEN, open_csv),
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(details, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return details


def import_requirements(path: Path, out_json: Path, open_csv: Path) -> dict:
    headers, rows = read_rows(path)

    def block(mapping: dict) -> dict:
        return {name: describe([rating(r, find_column(headers, key)) for r in rows]) for name, key in mapping.items()}

    features = block(REQ_FEATURES)
    summary = {
        'respondents': len(rows),
        'profile': {'year_of_study': counts(rows, find_column(headers, 'year of study', False)),
                    'programme_area': counts(rows, find_column(headers, 'programme area', False)),
                    'deadlines_per_week': counts(rows, find_column(headers, 'deadlines do you usually have', False)),
                    'current_tools': counts(rows, find_column(headers, 'tools do you currently use', False), True),
                    'plans_in_advance': counts(rows, find_column(headers, 'plan your study time in advance', False))},
        'problems_agreement_1to5': block(REQ_PROBLEMS),
        'feature_importance_1to5': features,
        'feature_ranking_by_mean': [n for n, _ in sorted(features.items(), key=lambda kv: -kv[1].get('mean', 0))],
        'attitudes_1to5': block(REQ_ATTITUDES),
        'reminder_timing': counts(rows, find_column(headers, 'reminded before a deadline', False), True),
        'session_length': counts(rows, find_column(headers, 'length of study session', False)),
        'open_answers_written': write_open_answers(rows, headers, REQ_OPEN, open_csv),
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('form', choices=('evaluation', 'requirements'))
    parser.add_argument('--input', required=True, type=Path, help='CSV downloaded from the responses sheet')
    args = parser.parse_args()
    try:
        if args.form == 'evaluation':
            result = import_evaluation(args.input, ROOT / 'data' / 'user_evaluation_responses.csv',
                                       ROOT / 'docs' / 'evidence' / 'user_evaluation_details.json',
                                       ROOT / 'data' / 'user_evaluation_open_answers.csv')
            print(json.dumps(result, indent=2, ensure_ascii=False))
            print('\nNext: python -m evaluation.analyze_user_survey --input data/user_evaluation_responses.csv')
        else:
            result = import_requirements(args.input, ROOT / 'docs' / 'evidence' / 'requirement_survey_summary.json',
                                         ROOT / 'data' / 'requirement_survey_open_answers.csv')
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
