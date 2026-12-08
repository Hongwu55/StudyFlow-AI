"""Unit tests for the CP2 final-version features and fixes.

Covers: injected clock (time-bomb regression), activity log, scheduling strategies and
free-time calculation, productivity insights, weekly calendar, data export/erase,
passcode gate, and chatbot task creation, date parsing, intents, privacy and fallback.
All tests use temporary databases and fixed reference times; no network access.
"""
from __future__ import annotations

import io
import json
from datetime import date, datetime, time, timedelta

import pytest

from src.calendar_service import calendar_items, day_agenda, week_start
from src.chatbot_service import (ChatbotError, answer_question, build_messages, classify_intent,
                                 completions_url, confirm_action, is_local_endpoint, llm_settings,
                                 parse_due, propose_create_action, redact, redact_snapshot,
                                 student_snapshot)
from src.data_service import export_all_data, reset_all_data
from src.event_service import create_event, list_events
from src.insights_service import productivity_insights
from src.preference_service import get_preferences, set_preferences
from src.reminder_service import list_reminders, respond_to_reminder, due_reminders, sync_reminders
from src.scheduling_service import (free_study_minutes, generate_schedule, list_study_blocks,
                                    save_study_blocks)
from src.security import LOCKOUT_SECONDS, MAX_ATTEMPTS, attempt_unlock, configured_passcode, verify_passcode
from src.storage import list_activity, stamp_to_local, utc_stamp
from src.task_service import create_task, get_task, list_tasks, set_task_status, update_task

NOW = datetime(2026, 12, 7, 8, 0)  # Monday


def at(days=0, hour=8, minute=0):
    return datetime.combine((NOW + timedelta(days=days)).date(), time(hour, minute))


def add(db, title='Task', deadline=None, minutes=60, importance=3, difficulty=3, **extra):
    return create_task(title=title, category=extra.pop('category', 'Assignment'),
                       deadline=deadline or at(3, 17), estimated_minutes=minutes, importance=importance,
                       difficulty=difficulty, now=extra.pop('now', NOW), path=db, **extra)


# ------------------------------------------------------------------ clock and activity log
def test_update_uses_injected_clock_not_wall_clock(db_path):
    """Regression for the Stage 6 'time bomb': edits used the real clock."""
    tid = add(db_path, deadline=datetime(2026, 1, 10, 17, 0), now=datetime(2026, 1, 1, 9, 0))
    update_task(tid, title='Renamed', description='', category='Assignment', deadline=datetime(2026, 1, 12, 17, 0),
                estimated_minutes=60, importance=3, difficulty=3, status='In progress',
                now=datetime(2026, 1, 1, 10, 0), path=db_path)
    assert get_task(tid, path=db_path)['title'] == 'Renamed'


def test_activity_log_records_task_lifecycle(db_path):
    tid = add(db_path)
    update_task(tid, title='Task v2', description='', category='Assignment', deadline=at(4, 17), estimated_minutes=60,
                importance=4, difficulty=3, status='Not started', now=NOW, path=db_path)
    set_task_status(tid, 'Completed', now=at(1, 9), path=db_path)
    types = [a['event_type'] for a in list_activity(path=db_path)]
    assert types == ['task_created', 'task_updated', 'task_completed']
    updated = list_activity(event_type='task_updated', path=db_path)[0]
    assert set(updated['detail']['changed_fields']) == {'title', 'deadline', 'importance'}
    completed = list_activity(event_type='task_completed', path=db_path)[0]
    assert completed['detail']['on_time'] is True and completed['occurred_at'] == at(1, 9).isoformat(timespec='minutes')


def test_utc_stamp_round_trip_to_local_time():
    local = datetime(2026, 12, 7, 23, 30)
    stamp = utc_stamp(local)
    assert stamp.startswith('2026-12-07T15:30')  # MYT is UTC+8
    assert stamp_to_local(stamp) == local


def test_completion_releases_future_blocks_and_trims_running_block(db_path):
    tid = add(db_path, deadline=at(3, 22), minutes=240)
    save_study_blocks([{'task_id': tid, 'start_at': at(0, 9).isoformat(timespec='minutes'),
                        'end_at': at(0, 10, 30).isoformat(timespec='minutes')},
                       {'task_id': tid, 'start_at': at(1, 9).isoformat(timespec='minutes'),
                        'end_at': at(1, 10).isoformat(timespec='minutes')}], now=NOW, path=db_path)
    set_task_status(tid, 'Completed', now=at(0, 10), path=db_path)
    blocks = list_study_blocks(path=db_path)
    assert len(blocks) == 1 and blocks[0]['end_at'] == at(0, 10).isoformat(timespec='minutes')


# ------------------------------------------------------------------------- scheduling
def _limited_window_case(db):
    set_preferences(study_start=time(19), study_end=time(22), break_minutes=10, path=db)
    add(db, 'Due tonight', deadline=at(0, 22), minutes=150, importance=2)
    add(db, 'Major assignment', deadline=at(2, 22), minutes=300, importance=5, difficulty=5)
    return dict(tasks=list_tasks(path=db), events=[], preferences=get_preferences(path=db), existing_blocks=[],
                now=NOW, days=7)


def test_auto_strategy_switches_to_edf_when_it_fits_more_work(db_path):
    case = _limited_window_case(db_path)
    priority = generate_schedule(**case, strategy='priority')
    auto = generate_schedule(**case, strategy='auto')
    assert priority['unscheduled'] and not auto['unscheduled']
    assert auto['strategy'] == 'deadline' and auto['strategy_requested'] == 'auto'
    assert set(auto['alternatives']) == {'priority', 'deadline'}
    assert auto['allocated_minutes'] > priority['allocated_minutes']


def test_auto_keeps_priority_order_when_equal(db_path):
    add(db_path, 'A', deadline=at(3, 17), minutes=60, importance=5)
    add(db_path, 'B', deadline=at(4, 17), minutes=60, importance=2)
    plan = generate_schedule(tasks=list_tasks(path=db_path), events=[], preferences=get_preferences(path=db_path),
                             existing_blocks=[], now=NOW, days=7, strategy='auto')
    assert plan['strategy'] == 'priority' and plan['allocation_percent'] == 100.0


def test_unknown_strategy_rejected(db_path):
    add(db_path)
    with pytest.raises(ValueError):
        generate_schedule(tasks=list_tasks(path=db_path), events=[], preferences=get_preferences(path=db_path),
                          existing_blocks=[], now=NOW, strategy='random')


def test_free_study_minutes_subtracts_events_and_sessions(db_path):
    prefs = {'study_start': '08:00', 'study_end': '22:00', 'break_minutes': 15}
    events = [{'start_at': at(0, 9).isoformat(timespec='minutes'), 'end_at': at(0, 11).isoformat(timespec='minutes')}]
    blocks = [{'start_at': at(0, 13).isoformat(timespec='minutes'), 'end_at': at(0, 14).isoformat(timespec='minutes')}]
    days = free_study_minutes(now=NOW, days=2, preferences={**prefs, 'event_gap_minutes': 0}, events=events,
                              blocks=blocks)
    assert days[0]['window_minutes'] == 14 * 60 and days[0]['busy_minutes'] == 180
    assert days[0]['free_minutes'] == 14 * 60 - 180 and days[1]['free_minutes'] == 14 * 60
    # version 1.9: by default 15 minutes before and after the event are not free study time either
    days = free_study_minutes(now=NOW, days=1, preferences=prefs, events=events, blocks=blocks)
    assert days[0]['busy_minutes'] == 180 + 30


def test_save_records_acceptance_statistics(db_path):
    tid = add(db_path, minutes=120)
    plan = generate_schedule(tasks=list_tasks(path=db_path), events=[], preferences=get_preferences(path=db_path),
                             existing_blocks=[], now=NOW, days=7)
    save_study_blocks(plan['blocks'][:1], now=NOW, path=db_path, proposed_count=len(plan['blocks']), edited_count=0)
    saved = list_activity(event_type='schedule_saved', path=db_path)[0]['detail']
    assert saved == {'accepted_blocks': 1, 'proposed_blocks': len(plan['blocks']), 'edited_blocks': 0}
    assert tid == plan['blocks'][0]['task_id']


# ---------------------------------------------------------------------------- insights
def test_productivity_insights_indicators(db_path):
    done = add(db_path, 'Done on time', deadline=at(1, 17))
    late = add(db_path, 'Done late', deadline=at(0, 9))
    add(db_path, 'Overdue', deadline=at(-1, 17))
    open_id = add(db_path, 'Open', deadline=at(2, 17), minutes=120)
    set_task_status(done, 'Completed', now=at(0, 10), path=db_path)
    set_task_status(late, 'Completed', now=at(0, 10), path=db_path)
    save_study_blocks([{'task_id': open_id, 'start_at': at(1, 9).isoformat(timespec='minutes'),
                        'end_at': at(1, 10).isoformat(timespec='minutes')}], now=at(0, 10), path=db_path,
                      proposed_count=4, edited_count=1)
    sync_reminders(now=at(0, 10), path=db_path)
    data = productivity_insights(now=at(0, 10), path=db_path)
    assert data['tasks']['completed'] == 2 and data['tasks']['completion_rate_pct'] == 50.0
    assert data['tasks']['on_time_completion_rate_pct'] == 50.0
    assert data['tasks']['overdue_open'] == 1
    assert data['planning']['plan_coverage_pct'] == 50.0  # 60 of 120 minutes planned
    assert data['planning']['recommendation_acceptance_rate_pct'] == 25.0
    assert data['planning']['recommended_blocks_edited_before_saving'] == 1
    assert len(data['daily']) == 7 and sum(d['planned_minutes'] for d in data['daily']) == 60


def test_insights_reminder_acceptance_and_chat_metrics(db_path):
    add(db_path, 'Urgent', deadline=at(0, 20), importance=5, difficulty=5)
    sync_reminders(now=NOW, path=db_path)
    first, second = due_reminders(now=at(0, 19, 30), path=db_path)[:2]
    respond_to_reminder(first['id'], action='Acknowledge', now=at(0, 19, 30), path=db_path)
    respond_to_reminder(second['id'], action='Dismiss', now=at(0, 19, 30), path=db_path)
    answer_question('What should I prioritise first?', now=NOW, path=db_path)
    data = productivity_insights(now=at(0, 19, 30), path=db_path)
    assert data['reminders']['acceptance_rate_pct'] == 50.0
    assert data['chatbot']['questions_answered'] == 1 and data['chatbot']['live_failure_rate_pct'] is None


def test_insights_rejects_bad_window(db_path):
    with pytest.raises(ValueError):
        productivity_insights(now=NOW, days=0, path=db_path)


# ---------------------------------------------------------------------------- calendar
def test_calendar_items_combine_events_sessions_deadlines(db_path):
    tid = add(db_path, 'Report', deadline=at(2, 17))
    create_event(title='Lecture', event_type='Class', start_at=at(0, 9), end_at=at(0, 11), path=db_path)
    save_study_blocks([{'task_id': tid, 'start_at': at(1, 9).isoformat(timespec='minutes'),
                        'end_at': at(1, 10).isoformat(timespec='minutes')}], now=NOW, path=db_path)
    items = calendar_items(start=week_start(NOW.date()), now=NOW, path=db_path)
    assert [i['kind'] for i in items] == ['Fixed event', 'Academic task', 'Deadline']
    assert day_agenda(items, at(2).date())[0]['title'] == 'Report'
    assert week_start(date(2026, 12, 10)) == date(2026, 12, 7)


def test_calendar_splits_event_crossing_midnight(db_path):
    create_event(title='Overnight trip', event_type='Personal', start_at=at(0, 22), end_at=at(1, 2), path=db_path)
    items = [i for i in calendar_items(start=NOW.date(), days=3, now=NOW, path=db_path) if i['kind'] == 'Fixed event']
    assert [(i['start'].hour, i['end'].hour) for i in items] == [(22, 0), (0, 2)]
    assert items[0]['end'].date() == at(1).date()


# ------------------------------------------------------------------ data export / erase
def test_export_contains_every_table_and_is_json(db_path):
    add(db_path)
    create_event(title='Lecture', event_type='Class', start_at=at(0, 9), end_at=at(0, 11), path=db_path)
    payload = export_all_data(now=NOW, path=db_path)
    assert set(payload['tables']) == {'tasks', 'fixed_events', 'study_blocks', 'reminders', 'preferences',
                                      'reminder_settings', 'activity_log'}
    json.dumps(payload)
    assert list_activity(event_type='data_exported', path=db_path)


def test_reset_requires_exact_confirmation_and_erases(db_path):
    add(db_path)
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=5, path=db_path)
    with pytest.raises(ValueError):
        reset_all_data(confirmation='delete', path=db_path)
    assert list_tasks(path=db_path)
    counts = reset_all_data(confirmation='DELETE', path=db_path)
    assert counts['tasks'] == 1 and not list_tasks(path=db_path) and not list_events(path=db_path)
    assert get_preferences(path=db_path)['study_start'] == '08:00'
    assert add(db_path) == 1  # identifiers restart after erasure


# --------------------------------------------------------------------------- security
def test_passcode_verification_and_lockout():
    assert verify_passcode('anything', '') is True
    assert verify_passcode('right', 'right') and not verify_passcode('wrong', 'right')
    state: dict = {}
    for attempt in range(MAX_ATTEMPTS - 1):
        ok, message = attempt_unlock(state, 'bad', 'right', 1000.0)
        assert not ok and 'attempt' in message
    ok, message = attempt_unlock(state, 'bad', 'right', 1000.0)
    assert not ok and 'Locked' in message
    ok, _ = attempt_unlock(state, 'right', 'right', 1000.0 + LOCKOUT_SECONDS / 2)
    assert not ok  # still locked even with the right passcode
    ok, _ = attempt_unlock(state, 'right', 'right', 1000.0 + LOCKOUT_SECONDS + 1)
    assert ok and state['unlocked']
    assert configured_passcode({'STUDYFLOW_PASSCODE': 'x1'}) == 'x1' and configured_passcode({}) == ''


# ---------------------------------------------------------------------------- chatbot
@pytest.mark.parametrize('text, expected', [
    ('tomorrow 9am', datetime(2026, 12, 8, 9, 0)),
    ('Friday 5pm', datetime(2026, 12, 11, 17, 0)),
    ('next monday', datetime(2026, 12, 14, 23, 59)),
    ('monday', datetime(2026, 12, 14, 23, 59)),
    ('in 3 days', datetime(2026, 12, 10, 23, 59)),
    ('in 2 weeks at 10:30', datetime(2026, 12, 21, 10, 30)),
    ('2026-12-20 18:00', datetime(2026, 12, 20, 18, 0)),
    ('15/12 noon', datetime(2026, 12, 15, 12, 0)),
    ('5 Jan', datetime(2027, 1, 5, 23, 59)),
    ('Dec 21 2026 8:15 pm', datetime(2026, 12, 21, 20, 15)),
    ('tonight', datetime(2026, 12, 7, 23, 59)),
    ('day after tomorrow midnight', datetime(2026, 12, 9, 23, 59)),
])
def test_parse_due_phrases(text, expected):
    assert parse_due(text, NOW) == expected


@pytest.mark.parametrize('text', ['sometime', '31/02', '13pm tomorrow', ''])
def test_parse_due_rejects_unrecognised(text):
    assert parse_due(text, NOW) is None


def test_create_proposal_fields(db_path):
    p = propose_create_action('Add task Presentation slides due Thursday 10:30, 90 min, important, hard',
                              now=NOW, path=db_path)
    assert p == {'action': 'create_task', 'title': 'Presentation slides', 'category': 'Assignment',
                 'estimated_minutes': 90, 'importance': 4, 'difficulty': 4, 'deadline': '2026-12-10T10:30'}


def test_create_uses_rightmost_cue_with_a_date(db_path):
    keep_by = propose_create_action('Add task Read paper by Smith due Friday', now=NOW, path=db_path)
    assert keep_by['title'] == 'Read paper by Smith' and keep_by['deadline'] == '2026-12-11T23:59'
    by_time = propose_create_action('Add task Essay due Friday by 5pm', now=NOW, path=db_path)
    assert by_time['title'] == 'Essay' and by_time['deadline'] == '2026-12-11T17:00'


def test_create_clarifies_missing_or_past_date_and_ignores_plans(db_path):
    assert propose_create_action('Add task Lab report', now=NOW, path=db_path)['action'] == 'clarify'
    assert propose_create_action('Add task Old essay due 1 Dec 2026', now=NOW, path=db_path)['action'] == 'clarify'
    assert propose_create_action('Create a study plan for this week', now=NOW, path=db_path) is None
    assert propose_create_action('What is due?', now=NOW, path=db_path) is None


def test_chat_task_creation_needs_confirmation_and_blocks_duplicates(db_path):
    result = answer_question('Add assignment Physics lab report due Friday 5pm', now=NOW, path=db_path)
    assert result['mode'] == 'confirmation' and not list_tasks(path=db_path)
    message = confirm_action(result['proposal'], now=NOW, path=db_path)
    assert 'added' in message
    task = list_tasks(path=db_path)[0]
    assert task['title'] == 'Assignment: Physics lab report' and task['deadline'] == '2026-12-11T17:00'
    with pytest.raises(ValueError):
        confirm_action(result['proposal'], now=NOW, path=db_path)


@pytest.mark.parametrize('question, intent', [
    ('Which task should I do first?', 'priority'),
    ('Suggest a study plan for this week', 'schedule_suggestion'),
    ('How much free time do I have?', 'free_time'),
    ('When am I free to study?', 'free_time'),
    ("What's my plan for today?", 'today_plan'),
    ('Plan for today?', 'today_plan'),
    ('How long are my breaks?', 'preferences'),
    ('Can you break down my assignment?', 'deadlines'),  # 'break down' is not a preference question
    ('What is due this week?', 'deadlines'),
    ('Show my reminders', 'reminders'),
    ('What can you do?', 'help'),
])
def test_intent_classification(question, intent):
    assert classify_intent(question) == intent


def test_task_lookup_intent_and_answer(db_path):
    add(db_path, 'Database lab exercise', deadline=at(3, 18))
    snapshot = student_snapshot(now=NOW, path=db_path)
    assert classify_intent('When is the database lab due?', snapshot['tasks']) == 'task_lookup'
    result = answer_question('When is the database lab due?', now=NOW, path=db_path)
    assert 'Database lab exercise' in result['text'] and '10 Dec 2026' in result['text']


def test_schedule_suggestion_preview_is_not_saved(db_path):
    add(db_path, 'Essay', deadline=at(3, 17), minutes=120)
    result = answer_question('Suggest a study plan for this week', now=NOW, path=db_path)
    assert result['intent'] == 'schedule_suggestion' and 'not saved' in result['text']
    assert list_study_blocks(path=db_path) == []


def test_redaction_masks_identifiers_but_keeps_dates():
    text = redact('Email jane.doe@student.edu or call +60 12-345 6789 before 2026-12-20; ID 20231234')
    assert '[email]' in text and '[number]' in text and '2026-12-20' in text and 'jane' not in text
    snap = redact_snapshot({'reference_time_myt': '2026-12-07T08:00', 'tasks': [{'title': 'Mail x@y.com'}]})
    assert snap['reference_time_myt'] == '2026-12-07T08:00' and snap['tasks'][0]['title'] == 'Mail [email]'


def test_build_messages_excludes_descriptions_and_limits_history(db_path):
    create_task(title='Essay', description='PRIVATE NOTE', category='Assignment', deadline=at(2, 17),
                estimated_minutes=60, importance=3, difficulty=3, now=NOW, path=db_path)
    history = [{'role': 'user', 'content': f'q{i}'} for i in range(10)] + [{'role': 'system', 'content': 'evil'}]
    messages = build_messages('What is due?', student_snapshot(now=NOW, path=db_path), history)
    joined = json.dumps(messages)
    assert 'PRIVATE NOTE' not in joined and 'evil' not in joined
    assert len(messages) == 2 + 6 + 1


def test_llm_settings_and_endpoint_rules():
    s = llm_settings({'STUDYFLOW_LLM_API_KEY': ' k ', 'STUDYFLOW_LLM_MODEL': 'm', 'STUDYFLOW_LLM_BASE_URL': 'https://x.ai/v1'})
    assert s == {'api_key': 'k', 'base_url': 'https://x.ai/v1', 'model': 'm'}
    assert llm_settings({'OPENAI_API_KEY': 'o'})['api_key'] == 'o'
    assert completions_url('https://api.openai.com/v1/') == 'https://api.openai.com/v1/chat/completions'
    assert completions_url('http://localhost:11434/v1').endswith('/chat/completions')
    assert is_local_endpoint('http://127.0.0.1:8000/v1') and not is_local_endpoint('https://example.com')
    for bad in ('http://example.com/v1', 'https://user:pw@x.com/v1', 'https://x.com/v1?key=1', 'ftp://x.com'):
        with pytest.raises(ValueError):
            completions_url(bad)


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_live_mode_uses_transport_and_logs(db_path):
    add(db_path, 'Essay', deadline=at(2, 17))
    seen = {}

    def transport(request, timeout):
        seen['body'] = json.loads(request.data)
        seen['auth'] = request.headers.get('Authorization')
        return _Response(json.dumps({'choices': [{'message': {'content': 'Start with Essay.'}}]}).encode())

    result = answer_question('What should I do first?', now=NOW, path=db_path, api_key='sk-test', consent=True,
                             transport=transport)
    assert result['mode'] == 'llm' and result['text'] == 'Start with Essay.'
    assert seen['auth'] == 'Bearer sk-test' and seen['body']['model']
    logged = list_activity(event_type='chat_answered', path=db_path)[-1]['detail']
    assert logged['mode'] == 'llm' and 'sk-test' not in json.dumps(logged)


def test_no_network_without_consent_and_fallback_on_failure(db_path):
    add(db_path, 'Essay', deadline=at(2, 17))
    calls = []

    def failing(request, timeout):
        calls.append(1)
        raise OSError('offline')

    offline = answer_question('What should I do first?', now=NOW, path=db_path, api_key='sk-test', consent=False,
                              transport=failing)
    assert offline['mode'] == 'offline' and not calls
    fallback = answer_question('What should I do first?', now=NOW, path=db_path, api_key='sk-test', consent=True,
                               transport=failing)
    assert fallback['mode'] == 'offline_fallback' and calls and 'Essay' in fallback['text']
    data = productivity_insights(now=NOW, path=db_path)
    assert data['chatbot']['live_failure_rate_pct'] == 100.0


def test_missing_key_for_remote_provider_is_reported(db_path):
    with pytest.raises(ChatbotError):
        from src.chatbot_service import send_api
        send_api([{'role': 'user', 'content': 'hi'}], api_key='', base_url='https://api.openai.com/v1')
