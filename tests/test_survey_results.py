"""Survey results: the readable report and the Evaluation Centre section, built from the aggregate summary files.

The tests use small made-up summaries in a temporary folder (clearly not survey data), so they pass on any computer.
One test checks that docs/SURVEY_RESULTS.md matches the real summary files when those are present.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import evaluation.survey_report as survey
from src.storage import init_db

ROOT = Path(__file__).resolve().parents[1]


def rating(mean, n=4, agree=50.0):
    return {'n': n, 'mean': mean, 'median': round(mean), 'min': 1, 'max': 5, 'sd': 1.0, 'agree_pct': agree}


SAMPLE = {
    'requirements': {
        'respondents': 4,
        'profile': {'year_of_study': {'Year 1': 3, 'Year 2': 1}},
        'problems_agreement_1to5': {'P1 sample problem': rating(3.0)},
        'feature_importance_1to5': {'FR1 sample feature': rating(4.5), 'FR5 sample chatbot': rating(4.75)},
        'feature_ranking_by_mean': ['FR5 sample chatbot', 'FR1 sample feature'],
        'attitudes_1to5': {'would use during semester': rating(4.25)},
        'reminder_timing': {'1 week before': 3, '1 day before': 1},
        'session_length': {'60 minutes': 4},
    },
    'evaluation': {
        'participants': 4, 'sus_mean': 70.0, 'sus_median': 70.0, 'sus_min': 60.0, 'sus_max': 80.0,
        'sus_sample_sd': 8.16, 'task_success_mean_pct': 87.5, 'usefulness_mean_1to5': 4.0,
        'confidence_before_mean_1to5': 3.0, 'confidence_after_mean_1to5': 3.5, 'confidence_mean_difference': 0.5,
        'confidence_paired_n': 4, 'interpretation_warning': 'Sample warning.',
    },
    'evaluation_details': {
        'participants': 4,
        'task_success_pct': {'T1': 100.0, 'T7': 75.0},
        'task_outcomes': {'T1': {'Completed easily': 4}, 'T7': {'Completed easily': 3, 'Could not complete': 1}},
        'total_task_minutes': {'n': 2, 'mean': 12.0, 'median': 12.0, 'min': 10.0, 'max': 14.0},
        'ai_feature_ratings_1to5': {'E4 chatbot accurate and useful': rating(3.25)},
        'confidence': {'before': rating(3.0), 'after': rating(3.5), 'improved_pct': 50.0},
    },
}


def write_sample(folder: Path, keys=SAMPLE) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for key in keys:
        (folder / survey.FILES[key]).write_text(json.dumps(SAMPLE[key]), encoding='utf-8')
    return folder


def test_load_returns_only_the_files_that_exist(tmp_path):
    assert survey.load_survey_results(tmp_path) == {}
    write_sample(tmp_path, ['evaluation'])
    assert set(survey.load_survey_results(tmp_path)) == {'evaluation'}


def test_report_shows_both_surveys_from_the_summaries(tmp_path):
    text = survey.build_report(survey.load_survey_results(write_sample(tmp_path)))
    assert '**4 respondents.**' in text and '**4 participants**' in text
    assert '| FR5 sample chatbot | 4 | 4.75 |' in text
    assert 'FR5 sample chatbot > FR1 sample feature' in text
    assert '| 1 week before | 3 | 75% |' in text
    assert '| SUS mean (0–100; 68 = average) | 70.0 |' in text
    assert '| T7 | Add a task using only the chatbot | 75% | 3 | 0 | 1 | 0 |' in text
    assert '3.0 → 3.5 (mean change +0.5, n = 4)' in text
    assert 'NFT02 (mean SUS ≥ 68 and task success ≥ 80%): **met**' in text
    assert '*Sample warning.*' in text


def test_report_says_when_a_summary_is_missing():
    text = survey.build_report({})
    assert 'Requirement survey\n\nThe summary file is not available' in text
    assert 'User evaluation\n\nThe summary files are not available' in text


def test_published_report_matches_the_real_summary_files():
    results = survey.load_survey_results()
    if len(results) < 3:
        pytest.skip('the real survey summary files are not on this computer')
    published = (ROOT / 'docs' / 'SURVEY_RESULTS.md').read_text(encoding='utf-8')
    assert published == survey.build_report(results), 'run: python -m evaluation.survey_report'


def test_summary_files_hold_no_personal_details():
    for name in survey.FILES.values():
        path = ROOT / 'docs' / 'evidence' / name
        if not path.exists():
            continue
        text = path.read_text(encoding='utf-8')
        assert '@' not in text and 'participant_code' not in text and 'feedback' not in text.lower()


@pytest.fixture
def ui(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'ui.sqlite3'
    monkeypatch.setenv('STUDYFLOW_DB', str(db))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    for name in ('STUDYFLOW_LLM_API_KEY', 'OPENAI_API_KEY', 'STUDYFLOW_LLM_BASE_URL'):
        monkeypatch.delenv(name, raising=False)
    init_db(db)

    def start(evidence: Path):
        monkeypatch.setattr(survey, 'EVIDENCE', evidence)
        app = st_testing.AppTest.from_file(str(ROOT / 'app.py'), default_timeout=90)
        app.run()
        from evaluation.ui_pages import open_page
        open_page(app, '🔬 Evaluation Centre')
        assert not app.exception, [e.value for e in app.exception]
        return app
    return tmp_path, start


def test_evaluation_centre_shows_the_survey_results(ui):
    tmp_path, start = ui
    app = start(write_sample(tmp_path / 'evidence'))
    assert any(s.value.startswith('4 · Survey results') for s in app.subheader)
    metrics = {m.label: m.value for m in app.metric}
    assert metrics['Respondents'] == '4'
    assert metrics['Most wanted feature'] == 'Sample chatbot'
    assert metrics['Mean SUS (68 = average)'] == '70.0'
    assert metrics['Mean task success'] == '87.5%'
    assert metrics['Confidence before → after'] == '3.0 → 3.5'


def test_evaluation_centre_without_summary_files(ui):
    tmp_path, start = ui
    app = start(tmp_path / 'empty')
    assert any('survey summary files are not on this computer' in i.value for i in app.info)
