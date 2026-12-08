"""Version 1.7: the trained language model in the chatbot (fake model here; the real one is tested if present)."""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import datetime, timedelta

import pytest

from src import chatbot_service as cs
from src import nlu_service
from src.task_service import create_task, set_task_status

NOW = datetime(2026, 12, 7, 9, 0)   # Monday


def understood(intent, confidence=0.97, **slots):
    spans = [{'label': label, 'start': 0, 'end': len(text), 'text': text} for label, text in slots.items()]
    return {'intent': intent, 'confidence': confidence, 'alternatives': [], 'slots': spans,
            'used': confidence >= nlu_service.CONFIDENCE}


@pytest.fixture
def model_says(monkeypatch):
    """Replace the language model by a fixed reading of the next message."""
    def say(reading):
        monkeypatch.setattr(cs, 'nlu_understand', lambda text: reading)
    return say


def ask(text, db, **kw):
    return cs.answer_question(text, now=NOW, path=db, log=False, **kw)


def add(db, title, days=3, status='Not started'):
    tid = create_task(title=title, description='', category='Assignment', deadline=NOW + timedelta(days=days),
                      estimated_minutes=60, importance=3, difficulty=3, now=NOW, path=db)
    if status != 'Not started':
        set_task_status(tid, status, path=db)
    return tid


# ------------------------------------------------------------------------ Malay dates for the date parser
@pytest.mark.parametrize('malay,expected', [
    ('esok 8 malam', datetime(2026, 12, 8, 20, 0)),
    ('Jumaat depan', datetime(2026, 12, 18, 23, 59)),
    ('Jumaat ni pukul 5 petang', datetime(2026, 12, 11, 17, 0)),
    ('lusa 2359', datetime(2026, 12, 9, 23, 59)),
    ('15 Disember', datetime(2026, 12, 15, 23, 59)),
    ('malam esok', datetime(2026, 12, 8, 23, 59)),
    ('Rabu 9 pagi', datetime(2026, 12, 9, 9, 0)),
    ('tengah hari esok', datetime(2026, 12, 8, 12, 0)),
    ('minggu depan', datetime(2026, 12, 14, 23, 59)),
    ('next Fri 11.59pm', datetime(2026, 12, 18, 23, 59)),     # English is left as it is
])
def test_malay_dates_become_dates_the_parser_reads(malay, expected):
    assert cs.parse_due(nlu_service.english_dates(malay), NOW) == expected


def test_english_text_is_not_changed():
    text = 'What is due on 10 December? Add task Essay due Friday 5pm, 2 hours, important'
    assert nlu_service.english_dates(text) == text
    assert nlu_service.english_dates('2 jam, susah gila, penting') == '2 hours, very hard, important'


# ------------------------------------------------------------------------------ routing in the chatbot
def test_manglish_add_request_becomes_a_normal_confirmation(db_path, model_says):
    model_says(understood('create_task', TASK='Accounting quiz', WHEN='esok 8 malam', DIFFICULTY='susah gila'))
    result = ask('eh tolong add Accounting quiz due esok 8 malam, susah gila', db_path)
    assert result['mode'] == 'confirmation' and result['understood_by'] == 'language model'
    proposal = result['proposal']
    assert proposal['action'] == 'create_task' and proposal['title'] == 'Accounting quiz'
    assert proposal['deadline'] == '2026-12-08T20:00' and proposal['difficulty'] == 5
    assert proposal['category'] == 'Exam'
    assert not cs.list_tasks(path=db_path)                        # nothing saved before Confirm


def test_unsure_model_leaves_the_answer_to_the_rules(db_path, model_says):
    model_says(understood('create_task', confidence=0.31, TASK='Accounting quiz', WHEN='esok'))
    result = ask('eh tolong add Accounting quiz esok', db_path)
    assert result['understood_by'] == 'rules' and result['nlu']['used'] is False
    assert result['mode'] != 'confirmation' or result['proposal'].get('deadline') is None


def test_clear_english_commands_still_go_to_the_rules_first(db_path, model_says):
    tid = add(db_path, 'Essay')
    model_says(understood('deadlines'))
    result = ask(f'Mark task #{tid} complete', db_path)
    assert result['understood_by'] == 'rules'
    assert result['proposal']['action'] == 'set_status' and result['proposal']['task_id'] == tid


def test_done_by_name_and_move_with_malay_date(db_path, model_says):
    tid = add(db_path, 'Microeconomics lab report')
    model_says(understood('mark_done', TASK='lab report Microeconomics'))
    result = ask('dah siap lab report Microeconomics', db_path)
    assert result['proposal'] == {'action': 'set_status', 'task_id': tid, 'title': 'Microeconomics lab report',
                                  'status': 'Completed', 'old_status': 'Not started'}
    model_says(understood('update_deadline', TASK_REF=f'#{tid}', WHEN='Jumaat depan 5 petang'))
    result = ask(f'lecturer extend #{tid} to Jumaat depan 5 petang', db_path)
    assert result['proposal']['action'] == 'update_deadline' and result['proposal']['deadline'] == '2026-12-18T17:00'


def test_reopen_by_name_and_unknown_task(db_path, model_says):
    tid = add(db_path, 'Database quiz', status='Completed')
    add(db_path, 'Statistics tutorial')
    model_says(understood('mark_not_started', TASK='database quiz'))
    assert ask('alamak database quiz belum siap lagi', db_path)['proposal']['status'] == 'Not started'
    model_says(understood('mark_done', TASK='Physics essay'))
    result = ask('dah hantar Physics essay', db_path)
    assert result['mode'] == 'clarify' and 'Physics essay' in result['text'] and result['proposal'] is None
    assert tid


def test_unreadable_date_is_asked_again_not_guessed(db_path, model_says):
    model_says(understood('create_task', TASK='FYP slides', WHEN='after raya'))
    result = ask('add FYP slides after raya', db_path)
    assert result['mode'] == 'clarify' and '“after raya”' in result['text'] and not cs.list_tasks(path=db_path)


def test_questions_use_the_model_intent_and_malay_dates(db_path, model_says):
    add(db_path, 'Statistics tutorial', days=1)
    add(db_path, 'FYP proposal', days=9)
    model_says(understood('deadlines', WHEN='esok'))
    text = ask('apa due esok?', db_path)['text']
    assert 'Tuesday 08 December 2026' in text and 'Statistics tutorial' in text and 'FYP' not in text
    model_says(understood('small_talk'))
    result = ask('tq bro', db_path)
    assert result['intent'] == 'small_talk' and result['text'].startswith("You're welcome")   # v1.14: thanks
    model_says(understood('out_of_scope'))
    assert ask('can you cook nasi lemak', db_path)['intent'] == 'fallback'


def test_lookup_of_a_missing_task_lists_the_tasks_instead_of_failing(db_path, model_says):
    add(db_path, 'Statistics tutorial')
    model_says(understood('task_lookup', TASK='Chemistry practical'))
    text = ask('bila Chemistry practical due?', db_path)['text']
    assert 'could not find a task called “Chemistry practical”' in text and 'Statistics tutorial' in text
    model_says(understood('task_lookup', TASK='stats tutorial'))
    assert ask('tell me about stats tutorial', db_path)['text'].startswith('I could not find')  # no strong match
    model_says(understood('task_lookup', TASK='Statistics tutorial'))
    assert '**#1 Statistics tutorial**' in ask('how is my Statistics tutorial', db_path)['text']


def test_without_a_model_the_chatbot_is_unchanged(db_path):
    result = ask('What is due this week?', db_path)     # conftest switches the model off
    assert result['understood_by'] == 'rules' and 'nlu' not in result
    assert nlu_service.status()['state'] == 'off' and nlu_service.understand('hi') is None


# --------------------------------------------------------------------------- downloading the model file
def _zip(files: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buffer.getvalue()


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_download_checks_the_sha256_and_unpacks_only_model_files(tmp_path):
    payload = _zip({'studyflow-nlu/model.onnx': b'onnx', 'studyflow-nlu/tokenizer.json': b'{}',
                    'studyflow-nlu/model_config.json': b'{}', 'studyflow-nlu/../evil.py': b'x'})
    info = {'url': 'https://example.test/m.zip', 'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}
    target = tmp_path / 'models' / 'studyflow-nlu'
    nlu_service.download(info, target, opener=lambda request, timeout: _Response(payload))
    assert sorted(p.name for p in target.iterdir()) == ['model.onnx', 'model_config.json', 'tokenizer.json']
    assert not (tmp_path / 'models' / 'evil.py').exists()
    with pytest.raises(ValueError, match='SHA-256'):
        nlu_service.download({**info, 'sha256': '0' * 64}, tmp_path / 'other',
                             opener=lambda request, timeout: _Response(payload))
    assert not (tmp_path / 'other').exists()
    with pytest.raises(ValueError, match='larger'):
        nlu_service.download({**info, 'bytes': 10}, tmp_path / 'other', opener=lambda r, timeout: _Response(payload))


def test_manifest_needs_https_and_a_sha256(tmp_path, monkeypatch):
    path = tmp_path / 'm.json'
    monkeypatch.setattr(nlu_service, 'MANIFEST', path)
    path.write_text(json.dumps({'url': 'http://example.test/m.zip', 'sha256': 'a' * 64}), encoding='utf-8')
    assert nlu_service.manifest() is None
    path.write_text(json.dumps({'url': 'https://example.test/m.zip', 'sha256': 'a' * 64}), encoding='utf-8')
    assert nlu_service.manifest()['url'].startswith('https://')


def test_failed_download_is_tried_again_later(monkeypatch):
    calls = []

    def failing_load():
        calls.append(1)
        nlu_service._set('error', 'HTTPError: 404')

    monkeypatch.setenv('STUDYFLOW_NLU', 'on')
    monkeypatch.setattr(nlu_service, '_load', failing_load)
    monkeypatch.setattr(nlu_service, '_state', {'model': None, 'state': 'not started', 'detail': '', 'thread': None,
                                                'failed_at': 0.0})
    assert nlu_service.start(wait=True) is None and nlu_service.status()['state'] == 'error'
    nlu_service.start(wait=True)
    assert len(calls) == 1                                    # not straight away
    nlu_service._state['failed_at'] -= nlu_service.RETRY_SECONDS
    nlu_service.start(wait=True)
    assert len(calls) == 2


def test_committed_manifest_names_the_github_release():
    info = nlu_service.manifest()          # models/studyflow-nlu.json, written by training/release/make_model_release.py
    assert info is not None and info['url'].startswith('https://github.com/Hongwu55/StudyFlow-AI/releases/download/')
    assert 50_000_000 < info['bytes'] < 300_000_000 and info['url'].endswith('.zip')


# ----------------------------------------------------------------------- the real model, where available
def test_real_model_reads_malaysian_messages(monkeypatch):
    pytest.importorskip('onnxruntime')
    pytest.importorskip('tokenizers')
    folder = nlu_service.local_model_dir()
    if folder is None:
        pytest.skip('no exported model on this machine')
    from src.nlu_model import NLUModel
    model = NLUModel(folder)
    reading = model.understand('eh tolong add Accounting quiz due esok 8 malam, susah gila')
    assert reading['intent'] == 'create_task' and reading['confidence'] >= nlu_service.CONFIDENCE
    assert nlu_service.slot_values(reading)['TASK'] == 'Accounting quiz'
    assert model.understand('apa due minggu ni?')['intent'] == 'deadlines'
