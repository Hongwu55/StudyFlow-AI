"""The importer must understand the CSV exported from the forms that create_forms.gs builds.

The question titles are read from the Apps Script itself, so the two cannot drift apart.
The answers below are synthetic test fixtures, not study data.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

from evaluation import google_forms as gf

GS = (Path(__file__).resolve().parents[1] / 'evaluation' / 'forms' / 'create_forms.gs').read_text(encoding='utf-8')


def gs_array(name: str) -> list[str]:
    body = re.search(rf'var {name} = \[(.*?)\];', GS, re.S).group(1)
    return [s.replace("\\'", "'") for s in re.findall(r"'((?:[^'\\]|\\.)*)'", body)]


def gs_titles(pattern: str) -> list[str]:
    return [t.replace("\\'", "'") for t in re.findall(pattern, GS)]


def write_csv(path: Path, headers: list[str], rows: list[list]) -> Path:
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)
    return path


def eval_headers() -> list[str]:
    singles = ['Year of study', 'Programme area', 'Which tools do you currently use to plan your study?']
    return (['Timestamp', 'Do you agree to take part in this evaluation?'] + singles +
            ["Before using StudyFlow AI: I feel confident managing my assignment deadlines."] +
            gs_array('TASKS') + ['About how many minutes did the eight tasks take you in total?'] +
            gs_array('SUS') + gs_array('EFFECTIVENESS') + gs_titles(r"open_\(form, '([^']+)'")[:5])


def test_evaluation_import(tmp_path):
    headers = eval_headers()
    n_profile = 3
    yes = 'Yes, I agree to take part'
    row1 = (['t', yes, 'Year 2', 'Computing / IT', 'Paper planner or notebook, To-do app (e.g. Todoist or TickTick)', 2] +
            ['Completed easily'] * 6 + ['Could not complete', 'Completed, with some difficulty'] + ['18'] +
            [4, 2, 4, 1, 4, 2, 5, 1, 4, 2] + [4, 4, 5, 3, 4, 4, 4, 5] + ['Schedule', '', '', '', 'What is due?'])
    row2 = (['t', yes, 'Year 3', 'Engineering', 'I do not use any tool', 3] + ['Completed easily'] * 8 + [''] +
            [3] * 10 + [3] * 8 + [''] * 5)
    row3 = ['t', 'No, I do not want to take part'] + [''] * (len(headers) - 2)
    assert len(row1) == len(headers) == len(row2)
    src = write_csv(tmp_path / 'eval.csv', headers, [row1, row2, row3])
    details = gf.import_evaluation(src, tmp_path / 'out.csv', tmp_path / 'd.json', tmp_path / 'open.csv')
    assert details['participants'] == 2
    assert details['task_success_pct']['T7'] == 50.0 and details['task_success_pct']['T8'] == 100.0
    assert details['confidence']['mean_paired_change'] == 1.0
    assert details['profile']['current_tools']['To-do app (e.g. Todoist or TickTick)'] == 1
    with (tmp_path / 'out.csv').open(encoding='utf-8') as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]['task_success_pct'] == '87.5' and rows[0]['SUS1'] == '4' and rows[1]['participant_code'] == 'P02'
    from src.evaluation_service import analyze_sus_responses
    stats = analyze_sus_responses(rows)            # the existing analysis accepts the imported file
    assert stats['task_success_mean_pct'] == 93.75
    assert json.loads((tmp_path / 'd.json').read_text(encoding='utf-8'))['open_answers_written'] == 2


def test_requirement_import(tmp_path):
    headers = (['Timestamp', 'Do you agree to take part in this survey?', 'Year of study', 'Programme area',
                'How many assignments, quizzes or other deadlines do you usually have in a week?',
                'Which tools do you currently use to plan your study?',
                'How often do you plan your study time in advance?'] + gs_array('PROBLEMS') + gs_array('FEATURES') +
               ['When would you like to be reminded before a deadline?', 'What length of study session suits you best?'] +
               gs_titles(r"scale_\(form, '(I would[^']+)'") +
               ['What is your biggest challenge in managing your study time?',
                'Is there a feature you would want that is not listed above?'])
    yes = 'Yes, I agree to take part'
    row = (['t', yes, 'Year 1', 'Business', '3-4', 'Phone or computer calendar', 'Sometimes'] + [4] * 6 +
           [5, 4, 3, 5, 2, 4, 3, 5] + ['1 day before, 3 hours before', '60 minutes', 4, 2, 4, 'Time', ''])
    assert len(row) == len(headers)
    src = write_csv(tmp_path / 'req.csv', headers, [row, row])
    summary = gf.import_requirements(src, tmp_path / 's.json', tmp_path / 'open.csv')
    assert summary['respondents'] == 2
    assert summary['feature_importance_1to5']['FR1 task management']['mean'] == 5
    assert summary['feature_ranking_by_mean'][0] in ('FR1 task management', 'FR4 schedule suggestions',
                                                    'Privacy (local data)')
    assert summary['reminder_timing'] == {'1 day before': 2, '3 hours before': 2}


def test_rejects_files_without_consenting_answers(tmp_path):
    src = write_csv(tmp_path / 'x.csv', ['Timestamp', 'Do you agree to take part in this survey?'], [['t', 'No']])
    with pytest.raises(ValueError):
        gf.import_requirements(src, tmp_path / 's.json', tmp_path / 'o.csv')
