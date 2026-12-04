"""Stage 4 reminder tests: pure rules + SQLite lifecycle + Stage 1–3 integration."""
from datetime import datetime, timedelta, time

import pytest
from src.reminder_service import (
    _dt, _leads, due_reminders, get_reminder_settings, is_quiet_hour,
    list_reminders, respond_to_reminder, set_reminder_settings, sync_reminders,
)
from src.storage import db_connection, init_db
from src.task_service import create_task, set_task_status, update_task, delete_task
from src.scheduling_service import save_study_blocks, reschedule_study_block, delete_study_block

NOW = datetime(2026, 12, 1, 9, 0)


def task(db, title='Assignment', due=None, importance=5):
    return create_task(path=db,title=title,description='',category='Assignment',
                       deadline=due or NOW+timedelta(hours=26),estimated_minutes=120,
                       importance=importance,difficulty=3)


def all_rem(db):
    return list_reminders(path=db)


def by_kind(db, kind):
    return [r for r in all_rem(db) if r['kind']==kind]


def test_stage3_schema_migrates_without_losing_existing_records(tmp_path):
    db=tmp_path/'stage3.sqlite3'
    # Construct a genuine pre-reminder Stage 3 schema, retaining data.
    import sqlite3
    with sqlite3.connect(db) as conn:
        conn.executescript('''
        CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT NOT NULL,
            description TEXT NOT NULL,category TEXT NOT NULL,deadline TEXT NOT NULL,
            estimated_minutes INTEGER NOT NULL, importance INTEGER NOT NULL,
            difficulty INTEGER NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL,updated_at TEXT NOT NULL,completed_at TEXT);
        CREATE TABLE fixed_events(id INTEGER PRIMARY KEY,title TEXT,event_type TEXT,
            start_at TEXT,end_at TEXT);
        CREATE TABLE preferences(id INTEGER PRIMARY KEY,study_start TEXT,
            study_end TEXT,break_minutes INTEGER);
        INSERT INTO preferences VALUES(1,'08:00','22:00',15);
        CREATE TABLE study_blocks(id INTEGER PRIMARY KEY,task_id INTEGER,
            start_at TEXT,end_at TEXT,created_at TEXT);
        INSERT INTO tasks VALUES(1,'Existing task','','Assignment',
            '2026-12-15T17:00',60,5,3,'Not started','2026-12-01','2026-12-01',NULL);
        INSERT INTO study_blocks VALUES(1,1,'2026-12-02T10:00','2026-12-02T11:00','2026-12-01');
        ''')
    init_db(db)
    with db_connection(db) as conn:
        assert conn.execute('SELECT title FROM tasks').fetchone()['title']=='Existing task'
        assert conn.execute('SELECT COUNT(*) AS n FROM study_blocks').fetchone()['n']==1
        assert conn.execute('SELECT COUNT(*) AS n FROM reminder_settings').fetchone()['n']==1
    sync_reminders(now=NOW,path=db)
    assert by_kind(db,'Study session')


def test_initial_settings_and_repeated_init(db_path):
    settings=get_reminder_settings(path=db_path)
    assert settings['enabled']==1
    assert settings['quiet_start']=='22:00'
    assert settings['quiet_end']=='08:00'
    init_db(db_path)
    assert get_reminder_settings(path=db_path)==settings


def test_valid_settings_and_no_quiet_window(db_path):
    set_reminder_settings(enabled=True,quiet_start='13:00',quiet_end='14:00',
                          study_lead_minutes=30,path=db_path)
    assert is_quiet_hour(datetime(2026,12,1,13,30),get_reminder_settings(path=db_path))
    assert not is_quiet_hour(datetime(2026,12,1,14,0),get_reminder_settings(path=db_path))
    set_reminder_settings(enabled=True,quiet_start='09:00',quiet_end='09:00',
                          study_lead_minutes=5,path=db_path)
    assert not is_quiet_hour(NOW,get_reminder_settings(path=db_path))


def test_overnight_quiet_boundaries(db_path):
    settings=get_reminder_settings(path=db_path)
    assert is_quiet_hour(datetime(2026,12,1,23,59),settings)
    assert is_quiet_hour(datetime(2026,12,2,7,59),settings)
    assert not is_quiet_hour(datetime(2026,12,2,8,0),settings)
    assert not is_quiet_hour(datetime(2026,12,1,12,0),settings)


@pytest.mark.parametrize('kw',[
    {'enabled':1,'quiet_start':'22:00','quiet_end':'08:00','study_lead_minutes':15},
    {'enabled':True,'quiet_start':'25:00','quiet_end':'08:00','study_lead_minutes':15},
    {'enabled':True,'quiet_start':'22:00','quiet_end':'08:00','study_lead_minutes':12},
    {'enabled':True,'quiet_start':'22:00','quiet_end':'08:00','study_lead_minutes':True},
])
def test_invalid_preferences_rejected(db_path,kw):
    with pytest.raises(ValueError):
        set_reminder_settings(path=db_path,**kw)


def test_deadline_reminders_created_and_repeated_sync_idempotent(db_path):
    task(db_path)
    a=sync_reminders(now=NOW,path=db_path)
    b=sync_reminders(now=NOW,path=db_path)
    assert a['created']>=1
    assert b=={'created':0,'cancelled':0}
    assert len(by_kind(db_path,'Deadline'))>=1
    assert all(r['scheduled_at'] <= r['target_at'] for r in all_rem(db_path))


def test_priority_level_changes_alert_schedule(db_path):
    task(db_path,due=NOW+timedelta(days=4),importance=1)
    sync_reminders(now=NOW,path=db_path)
    rows=by_kind(db_path,'Deadline')
    assert rows
    assert all(r['lead_minutes'] in (30,180,1440) for r in rows)


def test_catchup_if_task_added_just_before_due(db_path):
    task(db_path,due=NOW+timedelta(minutes=10))
    sync_reminders(now=NOW,path=db_path)
    rows=by_kind(db_path,'Deadline')
    assert len(rows)==1
    assert rows[0]['lead_minutes']==0
    assert rows[0]['scheduled_at']==NOW.isoformat(timespec='minutes')
    assert len(due_reminders(now=NOW,path=db_path))==1
    assert sync_reminders(now=NOW+timedelta(minutes=1),path=db_path)['created']==0


def test_future_reminders_not_due_yet(db_path):
    task(db_path,due=NOW+timedelta(days=3))
    sync_reminders(now=NOW,path=db_path)
    assert due_reminders(now=NOW,path=db_path)==[]


def test_reminder_quiet_hours_suppression_and_recovery(db_path):
    task(db_path,due=NOW+timedelta(minutes=10))
    sync_reminders(now=NOW,path=db_path)
    assert due_reminders(now=NOW,path=db_path)
    assert not due_reminders(now=datetime(2026,12,1,23,0),path=db_path)
    assert due_reminders(now=datetime(2026,12,2,8,0),path=db_path)  # queued while quiet
    assert not due_reminders(now=datetime(2026,12,2,10,0),path=db_path)  # >24h old


def test_disabled_notifications_are_hidden(db_path):
    task(db_path,due=NOW+timedelta(minutes=10))
    sync_reminders(now=NOW,path=db_path)
    set_reminder_settings(enabled=False,quiet_start='22:00',quiet_end='08:00',
                          study_lead_minutes=15,path=db_path)
    assert due_reminders(now=NOW,path=db_path)==[]
    with pytest.raises(ValueError):
        respond_to_reminder(all_rem(db_path)[0]['id'],action='Dismiss',now=NOW,path=db_path)


def test_acknowledge_no_reemission(db_path):
    task(db_path,due=NOW+timedelta(minutes=10))
    sync_reminders(now=NOW,path=db_path)
    id=all_rem(db_path)[0]['id']
    respond_to_reminder(id,action='Acknowledge',now=NOW,path=db_path)
    assert not due_reminders(now=NOW,path=db_path)
    sync_reminders(now=NOW,path=db_path)
    assert len(all_rem(db_path))==1
    assert all_rem(db_path)[0]['status']=='Acknowledged'


def test_dismiss_and_history_adaptation(db_path):
    tid=task(db_path,due=NOW+timedelta(hours=2))
    sync_reminders(now=NOW,path=db_path)
    # Force two historic dismissed outcomes for this same task, demonstrating
    # how the rule engine reads actual interaction history.
    with db_connection(db_path) as conn:
        for i in range(2):
            conn.execute('''INSERT INTO reminders(event_key,task_id,kind,task_title,
                target_at,scheduled_at,lead_minutes,priority_level,explanation,status,
                created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,'Dismissed',?,?)''',
                (f'old-dismiss-{i}',tid,'Deadline','Assignment',
                 (NOW-timedelta(days=1)).isoformat(timespec='minutes'),
                 (NOW-timedelta(days=2)).isoformat(timespec='minutes'),1440,
                 'High','Previously dismissed',NOW.isoformat(),NOW.isoformat()))
    assert _leads('High',{'dismissals':2,'snoozes':0})==(180,30)
    assert _leads('Medium',{'dismissals':2,'snoozes':0})==(30,)


def test_snooze_response_and_reappear(db_path):
    task(db_path,due=NOW+timedelta(minutes=50))
    sync_reminders(now=NOW,path=db_path)
    # Current earliest due depends on exactly what lead times can fit.
    alert_time=NOW+timedelta(minutes=20)
    row=due_reminders(now=alert_time,path=db_path)[0]
    respond_to_reminder(row['id'],action='Snooze',now=alert_time,snooze_minutes=15,path=db_path)
    stored=[r for r in all_rem(db_path) if r['id']==row['id']][0]
    assert stored['status']=='Snoozed'
    assert stored['snooze_count']==1
    assert stored['scheduled_at']==(NOW+timedelta(minutes=35)).isoformat(timespec='minutes')
    assert not due_reminders(now=NOW+timedelta(minutes=34),path=db_path)
    assert any(r['id']==row['id'] for r in due_reminders(now=NOW+timedelta(minutes=35),path=db_path))


def test_snooze_rejects_beyond_target(db_path):
    task(db_path,due=NOW+timedelta(minutes=10))
    sync_reminders(now=NOW,path=db_path)
    with pytest.raises(ValueError,match='shorter snooze'):
        respond_to_reminder(all_rem(db_path)[0]['id'],action='Snooze',now=NOW,
                            snooze_minutes=15,path=db_path)


def test_repeat_snooze_changes_new_reminder_lead(db_path):
    tid=task(db_path,due=NOW+timedelta(minutes=50))
    sync_reminders(now=NOW,path=db_path)
    alert_time=NOW+timedelta(minutes=20)
    row=due_reminders(now=alert_time,path=db_path)[0]
    respond_to_reminder(row['id'],action='Snooze',now=alert_time,snooze_minutes=5,path=db_path)
    respond_to_reminder(row['id'],action='Snooze',now=NOW+timedelta(minutes=25),
                        snooze_minutes=5,path=db_path)
    assert _leads('High',{'dismissals':0,'snoozes':2})==(1440,180,60)
    # Change deadline -> invalidate old pending and create new trigger with
    # history-driven 60-minute final alert.
    old=__import__('src.task_service',fromlist=['get_task']).get_task(tid,path=db_path)
    update_task(tid,title=old['title'],description=old['description'],category=old['category'],
                deadline=NOW+timedelta(hours=5),estimated_minutes=old['estimated_minutes'],
                importance=old['importance'],difficulty=old['difficulty'],status=old['status'],now=NOW,path=db_path)
    sync_reminders(now=NOW,path=db_path)
    new=[r for r in all_rem(db_path) if r['status']=='Pending']
    assert any(r['lead_minutes']==60 for r in new)


def test_response_invalid_or_future_rejected(db_path):
    task(db_path,due=NOW+timedelta(days=2))
    sync_reminders(now=NOW,path=db_path)
    row=all_rem(db_path)[0]
    with pytest.raises(ValueError,match='not due'):
        respond_to_reminder(row['id'],action='Dismiss',now=NOW,path=db_path)
    with pytest.raises(ValueError):
        respond_to_reminder(row['id'],action='Snooze',now=NOW,snooze_minutes=1,path=db_path)
    with pytest.raises(ValueError):
        respond_to_reminder(row['id'],action='erase',now=NOW,path=db_path)
    with pytest.raises(LookupError):
        respond_to_reminder(999999,action='Dismiss',now=NOW,path=db_path)


def test_completion_cancels_pending_reminders(db_path):
    tid=task(db_path)
    sync_reminders(now=NOW,path=db_path)
    set_task_status(tid,'Completed',now=NOW,path=db_path)
    sync_reminders(now=NOW,path=db_path)
    assert all(r['status']=='Cancelled' for r in by_kind(db_path,'Deadline'))


def test_deadline_update_cancels_old_and_creates_new(db_path):
    tid=task(db_path)
    sync_reminders(now=NOW,path=db_path)
    old_ids={r['id'] for r in all_rem(db_path)}
    t=__import__('src.task_service',fromlist=['get_task']).get_task(tid,path=db_path)
    update_task(tid,title=t['title'],description=t['description'],category=t['category'],
                deadline=NOW+timedelta(days=3),estimated_minutes=t['estimated_minutes'],
                importance=t['importance'],difficulty=t['difficulty'],status=t['status'],now=NOW,path=db_path)
    sync_reminders(now=NOW,path=db_path)
    assert all(r['status']=='Cancelled' for r in all_rem(db_path) if r['id'] in old_ids)
    assert any(r['status']=='Pending' for r in all_rem(db_path) if r['id'] not in old_ids)


def test_deleted_task_cancels_old_pending_preserves_audit(db_path):
    tid=task(db_path)
    sync_reminders(now=NOW,path=db_path)
    delete_task(tid,path=db_path)
    sync_reminders(now=NOW,path=db_path)
    assert all(r['status']=='Cancelled' for r in all_rem(db_path))
    assert all(r['task_id'] is None for r in all_rem(db_path))


def add_block(db,task_id,start,end):
    return save_study_blocks([{'task_id':task_id,'start_at':start,'end_at':end}],
                             now=NOW,path=db)


def test_study_session_reminder_created(db_path):
    tid=task(db_path,due=NOW+timedelta(days=2))
    start=NOW+timedelta(hours=2)
    add_block(db_path,tid,start,start+timedelta(minutes=60))
    sync_reminders(now=NOW,path=db_path)
    alerts=by_kind(db_path,'Study session')
    assert len(alerts)==1
    assert alerts[0]['lead_minutes']==15
    assert alerts[0]['scheduled_at']==(start-timedelta(minutes=15)).isoformat(timespec='minutes')


def test_rescheduled_study_session_cancels_old_alert(db_path):
    tid=task(db_path,due=NOW+timedelta(days=2))
    start=NOW+timedelta(hours=2)
    add_block(db_path,tid,start,start+timedelta(minutes=60))
    sync_reminders(now=NOW,path=db_path)
    old=by_kind(db_path,'Study session')[0]
    with db_connection(db_path) as conn:
        bid=conn.execute('SELECT id FROM study_blocks').fetchone()['id']
    moved=start+timedelta(hours=3)
    reschedule_study_block(bid,start_at=moved,end_at=moved+timedelta(minutes=60),
                           now=NOW,path=db_path)
    sync_reminders(now=NOW,path=db_path)
    alerts=by_kind(db_path,'Study session')
    assert any(r['id']==old['id'] and r['status']=='Cancelled' for r in alerts)
    assert any(r['status']=='Pending' and r['target_at']==moved.isoformat(timespec='minutes') for r in alerts)


def test_removed_study_session_is_cancelled(db_path):
    tid=task(db_path,due=NOW+timedelta(days=2))
    start=NOW+timedelta(hours=2)
    add_block(db_path,tid,start,start+timedelta(minutes=60))
    sync_reminders(now=NOW,path=db_path)
    with db_connection(db_path) as conn:
        bid=conn.execute('SELECT id FROM study_blocks').fetchone()['id']
    delete_study_block(bid,path=db_path)
    sync_reminders(now=NOW,path=db_path)
    assert all(r['status']=='Cancelled' for r in by_kind(db_path,'Study session'))


def test_scheduled_study_event_lead_changes_for_new_sessions(db_path):
    tid=task(db_path,due=NOW+timedelta(days=2))
    set_reminder_settings(enabled=True,quiet_start='22:00',quiet_end='08:00',
                          study_lead_minutes=30,path=db_path)
    start=NOW+timedelta(hours=3)
    add_block(db_path,tid,start,start+timedelta(minutes=60))
    sync_reminders(now=NOW,path=db_path)
    assert by_kind(db_path,'Study session')[0]['lead_minutes']==30


def test_study_session_catchup_stable(db_path):
    tid=task(db_path,due=NOW+timedelta(days=2))
    start=NOW+timedelta(minutes=10)
    add_block(db_path,tid,start,start+timedelta(minutes=60))
    sync_reminders(now=NOW,path=db_path)
    rows=by_kind(db_path,'Study session')
    assert len(rows)==1 and rows[0]['lead_minutes']==0
    sync_reminders(now=NOW+timedelta(minutes=1),path=db_path)
    assert len(by_kind(db_path,'Study session'))==1


def test_study_reminders_disappear_after_event_end(db_path):
    tid=task(db_path,due=NOW+timedelta(days=2))
    start=NOW+timedelta(minutes=10)
    add_block(db_path,tid,start,start+timedelta(minutes=60))
    sync_reminders(now=NOW,path=db_path)
    sync_reminders(now=NOW+timedelta(hours=2),path=db_path)
    assert all(r['status']=='Cancelled' for r in by_kind(db_path,'Study session'))


def test_history_of_action_persists_after_new_connection(db_path):
    task(db_path,due=NOW+timedelta(minutes=10))
    sync_reminders(now=NOW,path=db_path)
    row=due_reminders(now=NOW,path=db_path)[0]
    respond_to_reminder(row['id'],action='Dismiss',now=NOW,path=db_path)
    from src.storage import init_db
    init_db(db_path)
    assert list_reminders(status='Dismissed',path=db_path)[0]['id']==row['id']


def test_only_one_type_of_id_reused_when_two_events(db_path):
    tid=task(db_path,due=NOW+timedelta(days=2))
    start=NOW+timedelta(hours=2)
    add_block(db_path,tid,start,start+timedelta(minutes=60))
    sync_reminders(now=NOW,path=db_path)
    kinds={r['kind'] for r in all_rem(db_path)}
    assert kinds=={'Deadline','Study session'}


def test_timezones_rejected():
    from datetime import timezone
    with pytest.raises(ValueError):
        _dt(datetime.now(timezone.utc))


@pytest.mark.parametrize('category,noun', [('Exam', 'exam'), ('Assignment', 'assignment'),
                                           ('Project', 'project'), ('Study', 'study task'),
                                           ('Other', 'task')])
def test_deadline_reminder_wording_follows_category(db_path, category, noun):
    create_task(path=db_path, title=f'{category} item', description='', category=category,
                deadline=NOW + timedelta(hours=26), estimated_minutes=60, importance=5, difficulty=3)
    sync_reminders(now=NOW, path=db_path)
    notes = {r['explanation'] for r in by_kind(db_path, 'Deadline')}
    assert notes and all(f'-priority {noun} deadline is approaching' in n for n in notes)
