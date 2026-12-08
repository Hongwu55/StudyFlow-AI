"""Version 1.8: more changes by chatting (all confirmed first) and undo of the last one.

Classes and fixed events ("I have AI tutorial every Tuesday 2-4pm"), study sessions ("I finished tonight's
session", "skip", "move", "I studied 1 hour on ..."), task edits and deletes, "undo", and follow-up buttons.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from src import chatbot_service as cs
from src.event_service import create_event, list_events
from src.scheduling_service import list_study_blocks, save_study_blocks
from src.task_service import create_task, get_task, list_tasks

NOW = datetime(2026, 12, 7, 17, 40)   # Monday evening


def add(db, title, days=4, minutes=180):
    return create_task(title=title, description='', category='Assignment', deadline=NOW + timedelta(days=days),
                       estimated_minutes=minutes, importance=3, difficulty=3, now=NOW, path=db)


@pytest.fixture
def week(db_path):
    """Three tasks, a class tomorrow, a study session tonight and one tomorrow morning."""
    ids = {'essay': add(db_path, 'Essay draft'), 'quiz': add(db_path, 'Accounting quiz', days=3),
           'lab': add(db_path, 'Database lab report', days=6)}
    create_event(title='AI tutorial', event_type='Class', start_at=datetime(2026, 12, 8, 14),
                 end_at=datetime(2026, 12, 8, 16), path=db_path)
    save_study_blocks([{'task_id': ids['essay'], 'start_at': '2026-12-07T19:00', 'end_at': '2026-12-07T20:00'},
                       {'task_id': ids['lab'], 'start_at': '2026-12-08T09:00', 'end_at': '2026-12-08T10:00'}],
                      now=datetime(2026, 12, 7, 9), path=db_path)
    return ids


def ask(text, db, last=None, now=NOW):
    return cs.answer_question(text, now=now, path=db, log=False, last_change=last)


def confirm(result, db, now=NOW):
    assert result['mode'] == 'confirmation', result['text']
    return cs.apply_action(result['proposal'], now=now, path=db)


# ------------------------------------------------------------------------------------------ time ranges
@pytest.mark.parametrize('text,start,end', [
    ('2-4pm', time(14), time(16)), ('10am–6pm', time(10), time(18)), ('14:00-16:00', time(14), time(16)),
    ('from 9.30 to 11am', time(9, 30), time(11)), ('10-12pm', time(10), time(12)), ('11am-1', time(11), time(13)),
    ('8 to 10pm', time(20), time(22)),
])
def test_time_ranges(text, start, end):
    assert cs.time_range(text)[:2] == (start, end)


@pytest.mark.parametrize('text', ['1-2 hours', '9-5', '15/12-16/12', 'Add task Essay due Friday 5pm, 2 to 3 hours'])
def test_not_time_ranges(text):
    assert cs.time_range(text) is None


# ------------------------------------------------------------------------------- classes and fixed events
def test_weekly_class_is_added_after_confirm(week, db_path):
    result = ask('I have Database lecture every Monday 9-11am', db_path)
    proposal = result['proposal']
    assert result['intent'] == 'add_events' and proposal['title'] == 'Database lecture'
    assert proposal['event_type'] == 'Class' and len(proposal['events']) == cs.DEFAULT_REPEAT_WEEKS
    assert proposal['events'][0]['start_at'] == '2026-12-14T09:00'          # this Monday 9am has passed
    assert 'every Monday, 09:00 AM–11:00 AM' in result['text'] and len(list_events(path=db_path)) == 1
    message, undo = confirm(result, db_path)
    assert message.startswith('Added 12 × “Database lecture”') and len(list_events(path=db_path)) == 13
    assert undo['label'] == 'adding “Database lecture” to your fixed schedule'


def test_repeat_length_days_and_kinds(week, db_path):
    four = ask('add class Statistics tutorial every Wed and Fri 8-10am for 4 weeks', db_path)['proposal']
    assert four['title'] == 'Statistics tutorial' and four['days'] == ['Wednesday', 'Friday']
    assert len(four['events']) == 8
    until = ask('I work part-time every Saturday 10am-6pm until 26 Dec', db_path)['proposal']
    assert until['title'] == 'Part-time work' and until['event_type'] == 'Personal'
    assert [e['start_at'][:10] for e in until['events']] == ['2026-12-12', '2026-12-19', '2026-12-26']
    single = ask('dentist on Thursday 3-4pm', db_path)['proposal']
    assert single['repeat'] is False and single['events'] == [{'start_at': '2026-12-10T15:00',
                                                              'end_at': '2026-12-10T16:00'}]
    exam = ask('I have Accounting final exam on 15 Dec 9am-12pm', db_path)
    assert exam['proposal']['event_type'] == 'Exam' and 'add a task too' in exam['text']


def test_clashing_dates_are_left_out_and_named(week, db_path):
    result = ask('I have Tutoring every Tuesday 3-5pm for 2 weeks', db_path)
    assert [e['start_at'] for e in result['proposal']['events']] == ['2026-12-15T15:00']
    assert 'left out because they clash' in result['text'] and '“AI tutorial”' in result['text']
    clash = ask('dentist tomorrow 3-4pm', db_path)
    assert clash['mode'] == 'clarify' and 'AI tutorial' in clash['text']


def test_missing_time_or_day_is_asked(week, db_path):
    assert 'From what time to what time?' in ask('I have class every Wednesday', db_path)['text']
    assert 'Which day is it?' in ask('add class Biology lab 2-4pm', db_path)['text']


@pytest.mark.parametrize('text,intent', [
    ('Add task Essay part 2 due Friday 5pm', 'create_task'),
    ('I have an exam next Monday', 'new_commitment'),
    ('I have three assignments due this week', 'new_commitment'),
    ('Tomorrow 2-4pm', None),
    ('When am I free tomorrow 2-4pm?', None),
])
def test_other_messages_are_not_events(week, db_path, text, intent):
    result = ask(text, db_path)
    assert result['intent'] != 'add_events'
    if intent:
        assert result['intent'] == intent


def test_cancel_one_date_or_all_of_a_class(week, db_path):
    confirm(ask('I have AI lecture every Thursday 10am-12pm for 3 weeks', db_path), db_path)
    ambiguous = ask('cancel AI lecture', db_path)
    assert ambiguous['mode'] == 'clarify' and 'on 3 upcoming dates' in ambiguous['text']
    one = ask('cancel AI lecture on Thursday', db_path)['proposal']
    assert [e['start_at'] for e in one['events']] == ['2026-12-10T10:00']
    every = ask('delete all AI lecture', db_path)
    assert len(every['proposal']['events']) == 3
    message, _ = confirm(every, db_path)
    assert message == 'Deleted 3 × “AI lecture” from your Fixed Schedule.'
    assert [e['title'] for e in list_events(path=db_path)] == ['AI tutorial']
    tomorrow = ask("cancel tomorrow's AI tutorial", db_path)
    assert tomorrow['proposal']['events'][0]['start_at'] == '2026-12-08T14:00'


# ------------------------------------------------------------------------------------------ study sessions
def test_finish_skip_and_move_sessions(week, db_path):
    done = ask("I finished tonight's Essay session", db_path)
    assert done['intent'] == 'session_done' and done['proposal']['blocks'][0]['start_at'] == '2026-12-07T19:00'
    confirm(done, db_path)
    assert next(b for b in list_study_blocks(path=db_path) if b['task_id'] == week['essay'])['completed_at']
    assert get_task(week['essay'], path=db_path)['status'] == 'Not started'   # the task itself is not done
    move = ask('move my database lab session to 11am', db_path)
    assert move['proposal']['start_at'] == '2026-12-08T11:00' and move['proposal']['end_at'] == '2026-12-08T12:00'
    confirm(move, db_path)
    assert any(b['start_at'] == '2026-12-08T11:00' for b in list_study_blocks(path=db_path))
    skip = ask("skip tomorrow's session, I'm sick", db_path)
    assert skip['intent'] == 'session_skip'
    confirm(skip, db_path)
    assert not any(b['task_id'] == week['lab'] for b in list_study_blocks(path=db_path))


def test_session_moves_are_checked(week, db_path):
    late = ask('move my database lab session to 11pm', db_path)
    assert late['mode'] == 'clarify' and 'study window' in late['text']
    clash = ask('move my database lab session to 2pm', db_path)
    assert clash['mode'] == 'clarify' and 'conflicts' in clash['text']
    assert 'Saved academic tasks' in ask('Move my study session', db_path)['text']


def test_unknown_session_is_not_guessed(week, db_path):
    result = ask('I finished the Chemistry session', db_path)
    assert result['mode'] == 'clarify' and 'I studied 1 hour on' in result['text']


def test_study_without_a_session_is_recorded(week, db_path):
    result = ask('I studied 1.5 hours on the accounting quiz', db_path)
    assert result['proposal'] == {'action': 'log_study', 'task_id': week['quiz'], 'title': 'Accounting quiz',
                                  'minutes': 90}
    confirm(result, db_path)
    logged = [b for b in list_study_blocks(path=db_path) if b['task_id'] == week['quiz']]
    assert len(logged) == 1 and logged[0]['completed_at'] and logged[0]['end_at'] == '2026-12-07T17:40'
    assert 'How long did you study' in ask('I studied the database lab report', db_path)['text']


# -------------------------------------------------------------------------------------- editing tasks
def test_task_edits(week, db_path):
    longer = ask('the essay will take 5 hours', db_path)
    assert longer['proposal']['changes'] == {'estimated_minutes': 300}
    confirm(longer, db_path)
    more = ask('the essay needs 2 more hours', db_path)['proposal']
    assert more['old'] == {'estimated_minutes': 300} and more['changes'] == {'estimated_minutes': 420}
    both = ask('make the quiz very important and very hard', db_path)['proposal']
    assert both['task_id'] == week['quiz'] and both['changes'] == {'importance': 5, 'difficulty': 5}
    assert ask('#3 is not important', db_path)['proposal']['changes'] == {'importance': 2}
    rename = ask('rename #3 to DB lab report', db_path)
    confirm(rename, db_path)
    assert get_task(week['lab'], path=db_path)['title'] == 'DB lab report'


def test_shorter_estimate_removes_sessions_that_no_longer_fit(week, db_path):
    save_study_blocks([{'task_id': week['lab'], 'start_at': '2026-12-09T09:00', 'end_at': '2026-12-09T11:00'}],
                      now=NOW, path=db_path)
    result = ask('the database lab report will take 1 hour', db_path)
    assert 'will be removed' in result['text']
    message, _ = confirm(result, db_path)
    assert '1 planned academic task(s) that no longer fit were removed' in message


def test_edits_leave_other_messages_alone(week, db_path):
    assert ask('Why is the essay more important than the quiz?', db_path)['intent'] == 'priority'
    assert ask('Studying is hard', db_path)['intent'] != 'edit_task'
    assert ask('How long will the essay take?', db_path)['mode'] != 'confirmation'


# ------------------------------------------------------------------------------------- deleting tasks
def test_delete_task_and_unknown(week, db_path):
    result = ask("remove the quiz, it's cancelled", db_path)
    assert result['proposal']['task_id'] == week['quiz'] and 'You can undo it' in result['text']
    assert ask('the accounting quiz is cancelled', db_path)['proposal']['action'] == 'delete_task'
    unknown = ask('delete the physics essay', db_path)
    assert unknown['mode'] == 'clarify' and 'could not find' in unknown['text']
    assert 'tick them' in ask('delete everything', db_path)['text']


# ------------------------------------------------------------------------------------------------- undo
def test_undo_puts_everything_back(week, db_path):
    # deleting a task with its study session, then undo
    _, undo = confirm(ask('delete task #1', db_path), db_path)
    assert get_task(week['essay'], path=db_path) is None
    result = ask('undo', db_path, last=undo)
    assert result['intent'] == 'undo' and 'deleting task #1 “Essay draft”' in result['text']
    message, again = confirm(result, db_path)
    assert again is None and message.startswith('Undone:')
    assert get_task(week['essay'], path=db_path)['title'] == 'Essay draft'
    assert any(b['task_id'] == week['essay'] for b in list_study_blocks(path=db_path))
    # completing a task removes its future sessions; undo brings them back
    _, undo = confirm(ask('Mark task #3 complete', db_path), db_path)
    assert not any(b['task_id'] == week['lab'] for b in list_study_blocks(path=db_path))
    confirm(ask('undo that', db_path, last=undo), db_path)
    assert get_task(week['lab'], path=db_path)['status'] == 'Not started'
    assert any(b['task_id'] == week['lab'] for b in list_study_blocks(path=db_path))
    # a new task added by chat is removed again
    _, undo = confirm(ask('Add task Poster draft due Friday 5pm', db_path), db_path)
    confirm(ask('Undo the last change', db_path, last=undo), db_path)
    assert 'Poster draft' not in [t['title'] for t in list_tasks(path=db_path)]


def test_undo_refuses_after_a_later_edit_and_without_a_change(week, db_path):
    _, undo = confirm(ask('the essay will take 5 hours', db_path), db_path)
    confirm(ask('make the essay very important', db_path), db_path)      # changed again since
    with pytest.raises(ValueError, match='cannot be undone safely'):
        confirm(ask('undo', db_path, last=undo), db_path)
    assert get_task(week['essay'], path=db_path)['importance'] == 5
    assert 'no change from this chat to undo' in ask('undo', db_path)['text']


# ------------------------------------------------------------------------------------ follow-up buttons
def test_follow_up_buttons(week, db_path):
    due = ask('What is due this week?', db_path)
    assert due['follow_ups'] == ['What should I prioritise first?', 'Suggest a study plan for this week',
                                 'I finished a task']
    assert ask('What should I prioritise first?', db_path)['follow_ups'][0] == 'Help me plan my day'
    assert ask('delete task #1', db_path)['follow_ups'] == []                  # waiting for Confirm
    assert 'Undo the last change' in cs.after_change_follow_ups('create_task')
    assert 'I have AI tutorial every Tuesday 2-4pm' in ask('help', db_path)['text']


def test_model_reading_of_a_finished_session_ticks_the_session(week, db_path, monkeypatch):
    monkeypatch.setattr(cs, 'nlu_understand', lambda text: {
        'intent': 'mark_done', 'confidence': 0.95, 'alternatives': [], 'used': True,
        'slots': [{'label': 'TASK', 'start': 8, 'end': 26, 'text': 'study session malam ni'}]})
    result = ask('dah siap study session malam ni', db_path)
    assert result['intent'] == 'session_done' and result['understood_by'] == 'language model'
    assert result['proposal']['blocks'][0]['task_id'] == week['essay']
