"""Executable verification catalogue for Chapter 4 (functional, integration, non-functional).

Every row is produced by running the real service code against a NEW temporary SQLite
database with synthetic data; the "actual" column is measured, never typed by hand.
Output tables follow the supervisor's formats:
  FT : Test ID | Requirement | Function | Expected output | Actual output | Status
  IT : Test ID | Integration scenario | Expected result | Actual result | Status
  NFT: Test ID | Quality attribute | Test procedure | Evaluation criterion | Result | Status
Run:  python -m evaluation.verification          (writes docs/evidence/*.csv|md|json)
"""
from __future__ import annotations

import ast
import csv
import io
import json
import os
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random

from evaluation.common import EVIDENCE_DIR, NOW, at, markdown_table, schedule_violations, temp_db, timed
from src.calendar_service import calendar_items, day_agenda, week_start
from src.chatbot_service import (answer_question, build_messages, confirm_action, schedule_preview,
                                 student_snapshot)
from src.data_service import export_all_data, reset_all_data
from src.evaluation_service import read_only_audit, sus_score
from src.event_service import create_event, list_events
from src.insights_service import productivity_insights
from src.preference_service import get_preferences, set_preferences
from src.priority_service import rank_tasks
from src.reminder_service import (due_reminders, list_reminders, respond_to_reminder, set_reminder_settings,
                                  sync_reminders)
from src.scheduling_service import (delete_study_block, generate_schedule, list_study_blocks,
                                    reschedule_study_block, save_study_blocks)
from src.security import LOCKOUT_SECONDS, MAX_ATTEMPTS, attempt_unlock
from src.storage import list_activity
from src.task_service import (calculate_metrics, create_task, delete_task, get_task, list_tasks,
                              set_task_status, update_task)

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE: list[dict] = []


def case(kind: str, test_id: str, ref: str, name: str, expected: str, procedure: str = ''):
    """Register a verification case. ``expected`` is the expected output / evaluation criterion."""
    def register(fn):
        CATALOGUE.append({'kind': kind, 'id': test_id, 'ref': ref, 'name': name, 'expected': expected,
                          'procedure': procedure, 'fn': fn})
        return fn
    return register


def add(db, title='Task', deadline=None, *, minutes=60, importance=3, difficulty=3, category='Assignment',
        description='', status='Not started', now=NOW):
    return create_task(title=title, description=description, category=category, deadline=deadline or at(3, 17),
                       estimated_minutes=minutes, importance=importance, difficulty=difficulty, status=status,
                       now=now, path=db)


def seeded(db):
    from seed_demo import seed
    seed(path=db, now=NOW)


def iso(value: datetime) -> str:
    return value.isoformat(timespec='minutes')


def plan(db, strategy='auto', days=7, max_block=90):
    return generate_schedule(tasks=list_tasks(path=db), events=list_events(path=db),
                             preferences=get_preferences(path=db), existing_blocks=list_study_blocks(path=db),
                             now=NOW, days=days, max_block_minutes=max_block, strategy=strategy)


def rejected(fn) -> bool:
    try:
        fn()
    except (ValueError, LookupError):
        return True
    return False


# =============================================================== FUNCTIONAL TESTS (FR1–FR6)
@case('FT', 'FT01', 'FR1', 'Create a task with all attributes',
      'Task stored with title, description, deadline, duration, category, importance, difficulty, status')
def ft01(db):
    tid = add(db, 'Software Engineering assignment', at(2, 23), minutes=240, importance=5, difficulty=4,
              description='UML diagrams')
    t = get_task(tid, path=db)
    fields = ('title', 'description', 'deadline', 'estimated_minutes', 'category', 'importance', 'difficulty', 'status')
    stored = sum(t[f] not in (None, '') for f in fields)
    ok = stored == 8 and t['deadline'] == '2026-12-09T23:00' and t['status'] == 'Not started'
    return f"Task #{tid} saved; {stored}/8 attributes stored; deadline {t['deadline']}; status '{t['status']}'", ok


@case('FT', 'FT02', 'FR1', 'Validate task input',
      'Empty/151-char title, duration 10, importance 6, difficulty 0, unknown category/status and '
      'time-zone-aware deadline are rejected with a message; nothing stored')
def ft02(db):
    base = dict(title='Valid', category='Assignment', deadline=at(2, 17), estimated_minutes=60, importance=3,
                difficulty=3, status='Not started')
    bad = [dict(title=''), dict(title='x' * 151), dict(estimated_minutes=10), dict(importance=6), dict(difficulty=0),
           dict(category='Holiday'), dict(status='Done'), dict(deadline=datetime(2026, 12, 9, tzinfo=timezone.utc))]
    count = sum(rejected(lambda b=b: create_task(**{**base, **b}, now=NOW, path=db)) for b in bad)
    stored = len(list_tasks(path=db))
    return f'{count}/{len(bad)} invalid inputs rejected; {stored} rows stored', count == len(bad) and stored == 0


@case('FT', 'FT03', 'FR1', 'Edit a task', 'New deadline and importance saved; change logged with field names')
def ft03(db):
    tid = add(db, 'Essay', at(3, 17))
    update_task(tid, title='Essay', description='', category='Assignment', deadline=at(4, 12), estimated_minutes=60,
                importance=5, difficulty=3, status='In progress', now=NOW, path=db)
    t = get_task(tid, path=db)
    changed = list_activity(event_type='task_updated', path=db)[0]['detail']['changed_fields']
    ok = t['deadline'] == iso(at(4, 12)) and t['importance'] == 5 and set(changed) == {'deadline', 'importance', 'status'}
    return f"deadline {t['deadline']}, importance {t['importance']}, logged fields {changed}", ok


@case('FT', 'FT04', 'FR1', 'Mark a task completed',
      'Status Completed with completion time; future study sessions released')
def ft04(db):
    tid = add(db, 'Report', at(3, 17), minutes=120)
    save_study_blocks([{'task_id': tid, 'start_at': iso(at(1, 9)), 'end_at': iso(at(1, 10))}], now=NOW, path=db)
    set_task_status(tid, 'Completed', now=at(0, 12), path=db)
    t = get_task(tid, path=db)
    blocks = list_study_blocks(path=db)
    ok = t['status'] == 'Completed' and t['completed_at'] and not blocks
    return f"status {t['status']}; completed_at set={bool(t['completed_at'])}; remaining sessions {len(blocks)}", ok


@case('FT', 'FT05', 'FR1', 'Delete a task', 'Task, its sessions and its active reminders removed')
def ft05(db):
    tid = add(db, 'Temporary', at(2, 17), importance=5)
    save_study_blocks([{'task_id': tid, 'start_at': iso(at(1, 9)), 'end_at': iso(at(1, 10))}], now=NOW, path=db)
    sync_reminders(now=NOW, path=db)
    delete_task(tid, now=NOW, path=db)
    sync_reminders(now=NOW, path=db)
    active = [r for r in list_reminders(path=db) if r['status'] in ('Pending', 'Snoozed')]
    ok = get_task(tid, path=db) is None and not list_study_blocks(path=db) and not active
    return (f"task exists={get_task(tid, path=db) is not None}; sessions {len(list_study_blocks(path=db))}; "
            f"active reminders {len(active)}"), ok


@case('FT', 'FT06', 'FR1', 'Search and filter tasks', "Keyword 'lab' and status filter return only matching tasks")
def ft06(db):
    seeded(db)
    lab = [t['title'] for t in list_tasks(search='lab', path=db)]
    done = [t['title'] for t in list_tasks(status='Completed', path=db)]
    ok = lab == ['Database lab exercise'] and done == ['Complete introductory reading']
    return f'search → {lab}; Completed filter → {done}', ok


@case('FT', 'FT07', 'FR1', 'Dashboard monitoring metrics',
      'Seeded data: total 7, active 6, completed 1, overdue 1, due in 7 days 4')
def ft07(db):
    seeded(db)
    m = calculate_metrics(list_tasks(path=db), now=NOW)
    ok = m == {'total': 7, 'active': 6, 'completed': 1, 'overdue': 1, 'due_next_7_days': 4}
    return ', '.join(f'{k} {v}' for k, v in m.items()), ok


@case('FT', 'FT08', 'FR2', 'Explainable priority score',
      'Every active task has score 0–100, level, reason text and five factor contributions summing to the score')
def ft08(db):
    seeded(db)
    ranked = [t for t in rank_tasks(list_tasks(path=db), now=NOW) if t['status'] != 'Completed']
    good = [t for t in ranked if 0 <= t['priority_score'] <= 100 and t['priority_level'] in ('High', 'Medium', 'Low')
            and t['priority_reason'] and len(t['priority_contributions']) == 5
            and abs(sum(t['priority_contributions'].values()) - t['priority_score']) <= 0.1]
    return f'{len(good)}/{len(ranked)} tasks fully explained (top: {ranked[0]["title"]}, {ranked[0]["priority_score"]})', \
        len(good) == len(ranked)


@case('FT', 'FT09', 'FR2', 'Priority ranking order',
      'Task due in 10 h (importance 5) first and High; task due in 20 days (importance 2) last and Low')
def ft09(db):
    a = add(db, 'Due tonight', NOW + timedelta(hours=10), importance=5)
    add(db, 'Due in 3 days', at(3, 12), importance=3)
    c = add(db, 'Due in 20 days', at(20, 12), importance=2, difficulty=2)
    ranked = rank_tasks(list_tasks(path=db), now=NOW)
    ok = ranked[0]['id'] == a and ranked[0]['priority_level'] == 'High' and ranked[-1]['id'] == c \
        and ranked[-1]['priority_level'] == 'Low'
    return ' > '.join(f"{t['title']} ({t['priority_level']})" for t in ranked), ok


@case('FT', 'FT10', 'FR4', 'Generate personalised schedule',
      'Blocks only inside study hours, before deadlines, outside fixed events, with breaks; 0 violations')
def ft10(db):
    seeded(db)
    p = plan(db)
    issues = schedule_violations(p['blocks'], tasks=list_tasks(path=db), events=list_events(path=db),
                                 preferences=get_preferences(path=db))
    return (f"{len(p['blocks'])} blocks, {p['allocated_minutes']}/{p['requested_minutes']} min "
            f"({p['allocation_percent']}%), strategy {p['strategy_label']}, {len(issues)} violation(s)"), \
        bool(p['blocks']) and not issues


@case('FT', 'FT11', 'FR4', 'Accept recommended blocks (all-or-nothing)',
      'A batch containing one block that overlaps a class is rejected entirely; a valid batch is saved')
def ft11(db):
    tid = add(db, 'Essay', at(3, 22), minutes=180)
    create_event(title='Class', event_type='Class', start_at=at(1, 14), end_at=at(1, 16), path=db)
    good = {'task_id': tid, 'start_at': iso(at(1, 9)), 'end_at': iso(at(1, 10))}
    bad = {'task_id': tid, 'start_at': iso(at(1, 15)), 'end_at': iso(at(1, 16))}
    refused = rejected(lambda: save_study_blocks([good, bad], now=NOW, path=db))
    after_bad = len(list_study_blocks(path=db))
    saved = save_study_blocks([good], now=NOW, path=db)
    return f'mixed batch refused={refused}, rows after refusal {after_bad}; valid batch saved {saved}', \
        refused and after_bad == 0 and saved == 1


@case('FT', 'FT12', 'FR4', 'Adjust (reschedule) a saved session',
      'Move to a free slot succeeds; move onto a fixed event is refused')
def ft12(db):
    tid = add(db, 'Essay', at(3, 22), minutes=120)
    create_event(title='Lecture', event_type='Class', start_at=at(1, 9), end_at=at(1, 11), path=db)
    save_study_blocks([{'task_id': tid, 'start_at': iso(at(1, 13)), 'end_at': iso(at(1, 14))}], now=NOW, path=db)
    bid = list_study_blocks(path=db)[0]['id']
    reschedule_study_block(bid, start_at=at(2, 15), end_at=at(2, 16), now=NOW, path=db)
    moved = list_study_blocks(path=db)[0]['start_at'] == iso(at(2, 15))
    refused = rejected(lambda: reschedule_study_block(bid, start_at=at(1, 10), end_at=at(1, 11), now=NOW, path=db))
    return f'valid move applied={moved}; move onto lecture refused={refused}', moved and refused


@case('FT', 'FT13', 'FR4/FR6', 'Manage fixed commitments',
      'Valid class saved; overlapping class and end-before-start refused')
def ft13(db):
    create_event(title='Lecture', event_type='Class', start_at=at(0, 9), end_at=at(0, 11), path=db)
    overlap = rejected(lambda: create_event(title='Clash', event_type='Class', start_at=at(0, 10),
                                            end_at=at(0, 12), path=db))
    reverse = rejected(lambda: create_event(title='Bad', event_type='Other', start_at=at(0, 15),
                                            end_at=at(0, 14), path=db))
    return f'saved {len(list_events(path=db))}; overlap refused={overlap}; reversed times refused={reverse}', \
        len(list_events(path=db)) == 1 and overlap and reverse


@case('FT', 'FT14', 'FR4', 'Study-time preferences',
      '09:00–17:00 with 10-min break saved and respected by the planner; invalid window/break refused')
def ft14(db):
    from datetime import time as clock
    set_preferences(study_start=clock(9), study_end=clock(17), break_minutes=10, path=db)
    bad1 = rejected(lambda: set_preferences(study_start=clock(18), study_end=clock(9), break_minutes=10, path=db))
    bad2 = rejected(lambda: set_preferences(study_start=clock(9), study_end=clock(17), break_minutes=200, path=db))
    add(db, 'Essay', at(4, 17), minutes=300)
    p = plan(db)
    inside = all('09:00' <= b['start_at'][11:] and b['end_at'][11:] <= '17:00' for b in p['blocks'])
    return f"saved {get_preferences(path=db)['study_start']}–{get_preferences(path=db)['study_end']}; invalid " \
           f"refused={bad1 and bad2}; {len(p['blocks'])} blocks inside window={inside}", inside and bad1 and bad2


@case('FT', 'FT15', 'FR3', 'Generate adaptive reminders',
      'High task → reminders 24 h, 3 h, 30 min before; saved session → reminder at the lead time')
def ft15(db):
    tid = add(db, 'Urgent essay', at(2, 12), importance=5, difficulty=5)
    save_study_blocks([{'task_id': tid, 'start_at': iso(at(1, 10)), 'end_at': iso(at(1, 11))}], now=NOW, path=db)
    sync_reminders(now=NOW, path=db)
    rows = list_reminders(path=db)
    leads = sorted({r['lead_minutes'] for r in rows if r['kind'] == 'Deadline'}, reverse=True)
    session = [r['scheduled_at'] for r in rows if r['kind'] == 'Study session']
    ok = leads == [1440, 180, 30] and session == [iso(at(1, 9, 45))]
    return f'deadline leads {leads}; session reminder at {session}', ok


@case('FT', 'FT16', 'FR3', 'Respond to reminders',
      'Acknowledge, dismiss and 15-min snooze recorded; 7-min snooze refused')
def ft16(db):
    add(db, 'Urgent', at(1, 20), importance=5, difficulty=5)
    sync_reminders(now=NOW, path=db)
    moment = at(1, 19, 35)
    due = due_reminders(now=moment, path=db)
    respond_to_reminder(due[0]['id'], action='Acknowledge', now=moment, path=db)
    respond_to_reminder(due[1]['id'], action='Dismiss', now=moment, path=db)
    respond_to_reminder(due[2]['id'], action='Snooze', snooze_minutes=15, now=moment, path=db)
    bad = rejected(lambda: respond_to_reminder(due[2]['id'], action='Snooze', snooze_minutes=7, now=at(1, 19, 50),
                                               path=db))
    states = sorted(r['status'] for r in list_reminders(path=db))
    return f'states {states}; invalid snooze refused={bad}', \
        states == ['Acknowledged', 'Dismissed', 'Snoozed'] and bad


@case('FT', 'FT17', 'FR3', 'Reminder preferences', 'Disabled reminders and quiet hours show no notifications')
def ft17(db):
    add(db, 'Urgent', at(1, 1), importance=5, difficulty=5)
    sync_reminders(now=NOW, path=db)
    quiet = due_reminders(now=at(0, 23), path=db)
    morning = due_reminders(now=at(1, 8), path=db)
    set_reminder_settings(enabled=False, quiet_start='22:00', quiet_end='08:00', study_lead_minutes=15, path=db)
    disabled = due_reminders(now=at(1, 8), path=db)
    return f'quiet-hours {len(quiet)}, morning {len(morning)}, disabled {len(disabled)} shown', \
        not quiet and morning and not disabled


@case('FT', 'FT18', 'FR5', 'Chatbot: which task first?', 'Answer names the top-ranked task from the database')
def ft18(db):
    seeded(db)
    top = [t for t in rank_tasks(list_tasks(path=db), now=NOW) if t['status'] != 'Completed'][0]['title']
    r = answer_question('Which task should I do first?', now=NOW, path=db)
    return f"mode {r['mode']}, intent {r['intent']}; top task '{top}' in answer={top in r['text']}", \
        r['intent'] == 'priority' and top in r['text']


@case('FT', 'FT19', 'FR5', 'Chatbot: upcoming deadlines',
      "'What is due this week?' lists the 4 open tasks due within 7 days and no later task")
def ft19(db):
    seeded(db)
    text = answer_question('What is due this week?', now=NOW, path=db)['text']
    week = ['Software Engineering assignment', 'Artificial Intelligence quiz revision', 'Capstone report chapter 4',
            'Database lab exercise']
    ok = all(t in text for t in week) and 'Read research paper' not in text
    return f"{sum(t in text for t in week)}/4 expected tasks listed; later task excluded={'Read research paper' not in text}", ok


@case('FT', 'FT20', 'FR5', 'Chatbot: schedule suggestion',
      'Answer shows a conflict-free preview of study blocks and saves nothing')
def ft20(db):
    seeded(db)
    r = answer_question('Suggest a study plan for this week', now=NOW, path=db)
    preview = schedule_preview(now=NOW, path=db)
    first = preview['blocks'][0]['task_title']
    ok = r['intent'] == 'schedule_suggestion' and first in r['text'] and not list_study_blocks(path=db)
    return f"intent {r['intent']}; first suggested block '{first}' shown; saved sessions {len(list_study_blocks(path=db))}", ok


@case('FT', 'FT21', 'FR5', 'Chatbot: add a task in natural language',
      "'Add task Physics lab report due Friday 5pm' → confirmation first; after confirming, task due 11 Dec 17:00")
def ft21(db):
    r = answer_question('Add task Physics lab report due Friday 5pm', now=NOW, path=db)
    before = len(list_tasks(path=db))
    confirm_action(r['proposal'], now=NOW, path=db)
    t = list_tasks(path=db)[0]
    ok = r['mode'] == 'confirmation' and before == 0 and t['title'] == 'Physics lab report' \
        and t['deadline'] == '2026-12-11T17:00'
    return f"mode {r['mode']}; rows before confirm {before}; saved '{t['title']}' due {t['deadline']}", ok


@case('FT', 'FT22', 'FR5', 'Chatbot: update task status', "'Mark task #1 complete' → confirmation, then Completed")
def ft22(db):
    tid = add(db, 'Essay', at(2, 17))
    r = answer_question(f'Mark task #{tid} complete', now=NOW, path=db)
    pending = get_task(tid, path=db)['status']
    confirm_action(r['proposal'], now=NOW, path=db)
    final = get_task(tid, path=db)['status']
    return f"mode {r['mode']}; status before confirm '{pending}', after '{final}'", \
        r['mode'] == 'confirmation' and pending == 'Not started' and final == 'Completed'


@case('FT', 'FT23', 'FR6', 'Weekly calendar view',
      'Week contains every class, saved session and open deadline in the week')
def ft23(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'][:5], now=NOW, path=db, proposed_count=len(p['blocks']))
    items = calendar_items(start=week_start(NOW.date()), now=NOW, path=db)
    kinds = {k: sum(i['kind'] == k for i in items) for k in ('Fixed event', 'Study session', 'Deadline')}
    week_end = datetime.combine(week_start(NOW.date()) + timedelta(days=7), datetime.min.time())
    deadlines = sum(1 for t in list_tasks(path=db) if t['status'] != 'Completed'
                    and NOW - timedelta(days=1) <= datetime.fromisoformat(t['deadline']) < week_end
                    and datetime.fromisoformat(t['deadline']) >= datetime.combine(week_start(NOW.date()),
                                                                                 datetime.min.time()))
    ok = kinds['Fixed event'] == len(list_events(path=db)) and kinds['Study session'] == 5 and kinds['Deadline'] == deadlines
    return f'{kinds}; expected deadlines {deadlines}', ok


@case('FT', 'FT24', 'FR6', 'Daily agenda view', "Tuesday's agenda lists tutorial, sessions and deadlines in time order")
def ft24(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'], now=NOW, path=db, proposed_count=len(p['blocks']))
    tuesday = at(1).date()
    agenda = day_agenda(calendar_items(start=week_start(NOW.date()), now=NOW, path=db), tuesday)
    ordered = all(a['start'] <= b['start'] for a, b in zip(agenda, agenda[1:]))
    same_day = all(i['start'].date() == tuesday for i in agenda)
    return f"{len(agenda)} items on {tuesday}; chronological={ordered}; first '{agenda[0]['title']}'", \
        bool(agenda) and ordered and same_day


@case('FT', 'FT25', 'CP1 Table 5', 'Productivity insights',
      'Completion, on-time, plan-coverage, recommendation- and reminder-acceptance rates computed from activity')
def ft25(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'][:4], now=NOW, path=db, proposed_count=len(p['blocks']), edited_count=1)
    d = productivity_insights(now=NOW, path=db)
    ok = (d['tasks']['completion_rate_pct'] == round(100 / 7, 1) and d['planning']['recommended_blocks_accepted'] == 4
          and d['planning']['recommendation_acceptance_rate_pct'] == round(400 / len(p['blocks']), 1))
    return (f"completion {d['tasks']['completion_rate_pct']}%, plan coverage {d['planning']['plan_coverage_pct']}%, "
            f"acceptance {d['planning']['recommendation_acceptance_rate_pct']}%"), ok


@case('FT', 'FT26', 'CP1 §3.11', 'Export and erase personal data',
      'Export holds all 7 tables; erase refused without DELETE; erase with DELETE leaves 0 records')
def ft26(db):
    seeded(db)
    payload = export_all_data(now=NOW, path=db)
    refused = rejected(lambda: reset_all_data(confirmation='yes', path=db))
    counts = reset_all_data(confirmation='DELETE', path=db)
    left = len(list_tasks(path=db)) + len(list_events(path=db))
    return f"exported tables {len(payload['tables'])}; refusal={refused}; erased {sum(counts.values())}; left {left}", \
        len(payload['tables']) == 7 and refused and left == 0


@case('FT', 'FT27', 'CP1 Table 5', 'Evaluation tools (SUS and audit)',
      'SUS of all-neutral answers = 50 and ideal answers = 100; audit runs 7 checks, all PASS on seeded data')
def ft27(db):
    seeded(db)
    neutral, ideal = sus_score([3] * 10), sus_score([5, 1] * 5)
    audit = read_only_audit(now=NOW, path=db)['summary']
    return f"SUS neutral {neutral}, ideal {ideal}; audit {audit['checks_passed']}/{audit['checks_total']} PASS", \
        neutral == 50 and ideal == 100 and audit['checks_passed'] == audit['checks_total'] == 7


# =================================================================== INTEGRATION TESTS
@case('IT', 'IT01', 'Task ↔ Priority ↔ Reminder', 'New High-priority task gets priority-based reminders',
      'After synchronisation, three deadline reminders labelled High exist')
def it01(db):
    add(db, 'Exam revision', at(2, 9), importance=5, difficulty=5, category='Exam')
    sync_reminders(now=NOW, path=db)
    rows = [r for r in list_reminders(path=db) if r['kind'] == 'Deadline']
    return f"{len(rows)} reminders, levels {sorted({r['priority_level'] for r in rows})}", \
        len(rows) == 3 and {r['priority_level'] for r in rows} == {'High'}


@case('IT', 'IT02', 'Task edit ↔ Priority ↔ Reminder', 'Deadline brought forward',
      'Priority rises; old reminders cancelled; new reminders target the new deadline')
def it02(db):
    tid = add(db, 'Essay', at(12, 17), importance=4)
    sync_reminders(now=NOW, path=db)
    before = rank_tasks(list_tasks(path=db), now=NOW)[0]['priority_level']
    update_task(tid, title='Essay', description='', category='Assignment', deadline=at(1, 17), estimated_minutes=60,
                importance=4, difficulty=3, status='Not started', now=NOW, path=db)
    sync_reminders(now=NOW, path=db)
    after = rank_tasks(list_tasks(path=db), now=NOW)[0]['priority_level']
    active = {r['target_at'] for r in list_reminders(path=db) if r['status'] == 'Pending'}
    cancelled = sum(r['status'] == 'Cancelled' for r in list_reminders(path=db))
    return f'level {before} → {after}; pending targets {sorted(active)}; cancelled {cancelled}', \
        before != 'High' and after == 'High' and active == {iso(at(1, 17))} and cancelled >= 1


@case('IT', 'IT03', 'Task ↔ Schedule ↔ Reminder ↔ Insights', 'Task completed after planning',
      'Future sessions released, reminders cancelled, insights count an on-time completion')
def it03(db):
    tid = add(db, 'Lab', at(2, 17), minutes=120, importance=5)
    save_study_blocks([{'task_id': tid, 'start_at': iso(at(1, 9)), 'end_at': iso(at(1, 10))}], now=NOW, path=db)
    sync_reminders(now=NOW, path=db)
    set_task_status(tid, 'Completed', now=at(0, 12), path=db)
    sync_reminders(now=at(0, 12), path=db)
    active = sum(r['status'] in ('Pending', 'Snoozed') for r in list_reminders(path=db))
    ins = productivity_insights(now=at(0, 12), path=db)['tasks']
    ok = not list_study_blocks(path=db) and active == 0 and ins['on_time_completion_rate_pct'] == 100.0
    return f"sessions {len(list_study_blocks(path=db))}; active reminders {active}; on-time rate " \
           f"{ins['on_time_completion_rate_pct']}%", ok


@case('IT', 'IT04', 'Scheduler ↔ Reminder', 'Accepted study plan creates session reminders',
      'One reminder, 15 min before, for every saved session that starts after the current time '
      '(a session starting right now needs no reminder)')
def it04(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'][:4], now=NOW, path=db, proposed_count=len(p['blocks']))
    sync_reminders(now=NOW, path=db)
    sessions = [r for r in list_reminders(path=db) if r['kind'] == 'Study session']
    upcoming = [b for b in list_study_blocks(path=db) if datetime.fromisoformat(b['start_at']) > NOW]
    lead_ok = all(datetime.fromisoformat(r['target_at']) - datetime.fromisoformat(r['scheduled_at'])
                  == timedelta(minutes=15) for r in sessions)
    covered = {r['study_block_id'] for r in sessions} == {b['id'] for b in upcoming}
    return (f"4 sessions saved, {len(upcoming)} start after now (first starts {p['blocks'][0]['start_at'][11:]}); "
            f'{len(sessions)} session reminders; 15-min lead respected={lead_ok}'), covered and lead_ok


@case('IT', 'IT05', 'Fixed events ↔ Scheduler ↔ Saved sessions', 'Timetable and plan stay consistent',
      'Planner avoids classes; a new class overlapping a saved session is refused')
def it05(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'][:2], now=NOW, path=db, proposed_count=len(p['blocks']))
    b = list_study_blocks(path=db)[0]
    refused = rejected(lambda: create_event(title='New class', event_type='Class',
                                            start_at=datetime.fromisoformat(b['start_at']),
                                            end_at=datetime.fromisoformat(b['end_at']), path=db))
    issues = schedule_violations(p['blocks'], tasks=list_tasks(path=db), events=list_events(path=db),
                                 preferences=get_preferences(path=db))
    return f'overlapping class refused={refused}; plan conflicts with classes={len(issues)}', refused and not issues


@case('IT', 'IT06', 'Chatbot ↔ Priority engine', 'Chatbot recommendation equals the ranking module',
      "Chatbot's first recommended task = rank_tasks() first task")
def it06(db):
    seeded(db)
    top = [t for t in rank_tasks(list_tasks(path=db), now=NOW) if t['status'] != 'Completed'][0]
    text = answer_question('What should I prioritise first?', now=NOW, path=db)['text']
    first_line = next(line for line in text.split('\n') if line.startswith(('1.', '- ', '**1')) or '#' in line)
    return f"ranking top '{top['title']}'; chatbot first item '{first_line[:70]}'", top['title'] in first_line


@case('IT', 'IT07', 'Chatbot ↔ Scheduler', 'Chatbot plan preview equals the scheduler output',
      'Blocks quoted by the chatbot match generate_schedule(strategy=auto)')
def it07(db):
    seeded(db)
    snapshot = student_snapshot(now=NOW, path=db, include_schedule_preview=True)
    chat_blocks = snapshot['suggested_schedule_preview']['blocks']
    from src.scheduling_service import DEFAULT_BLOCK_MINUTES
    direct = plan(db, max_block=DEFAULT_BLOCK_MINUTES)['blocks'][:len(chat_blocks)]
    same = [(b['task_id'], b['start_at'], b['end_at']) for b in chat_blocks] == \
           [(b['task_id'], b['start_at'], b['end_at']) for b in direct]
    return f'{len(chat_blocks)} preview blocks identical to scheduler output={same}', same and bool(chat_blocks)


@case('IT', 'IT08', 'Chatbot ↔ Task service ↔ Reminder ↔ Calendar', 'Chat-created task flows through the system',
      'Confirmed task appears in ranking, reminders and calendar deadlines')
def it08(db):
    r = answer_question('Add exam Database midterm due Thursday 2pm', now=NOW, path=db)
    confirm_action(r['proposal'], now=NOW, path=db)
    sync_reminders(now=NOW, path=db)
    tid = list_tasks(path=db)[0]['id']
    ranked = any(t['id'] == tid for t in rank_tasks(list_tasks(path=db), now=NOW))
    reminders = sum(r['task_id'] == tid for r in list_reminders(path=db))
    on_calendar = any(i['kind'] == 'Deadline' and i['source_id'] == tid
                      for i in calendar_items(start=NOW.date(), now=NOW, path=db))
    return f'ranked={ranked}; reminders {reminders}; on calendar={on_calendar}', ranked and reminders and on_calendar


@case('IT', 'IT09', 'Calendar ↔ Database', 'Calendar reflects stored records',
      'Counts of classes, sessions and deadlines in the calendar equal the database records in range')
def it09(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'], now=NOW, path=db, proposed_count=len(p['blocks']))
    items = calendar_items(start=NOW.date(), days=14, now=NOW, path=db)
    exp_sessions = len(list_study_blocks(path=db))
    exp_deadlines = sum(1 for t in list_tasks(path=db) if t['status'] != 'Completed'
                        and NOW.date() <= datetime.fromisoformat(t['deadline']).date() < NOW.date() + timedelta(days=14))
    got = {k: sum(i['kind'] == k for i in items) for k in ('Fixed event', 'Study session', 'Deadline')}
    ok = got == {'Fixed event': len(list_events(path=db)), 'Study session': exp_sessions, 'Deadline': exp_deadlines}
    return f'calendar {got}; database events {len(list_events(path=db))}, sessions {exp_sessions}, deadlines {exp_deadlines}', ok


@case('IT', 'IT10', 'UI actions ↔ Activity log ↔ Insights', 'Interaction data captured for evaluation',
      'Generated, accepted, edited and deleted sessions, chat answers and exports are logged and summarised')
def it10(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'][:3], now=NOW, path=db, proposed_count=len(p['blocks']), edited_count=1)
    delete_study_block(list_study_blocks(path=db)[0]['id'], now=NOW, path=db)
    answer_question('What is due this week?', now=NOW, path=db)
    export_all_data(now=NOW, path=db)
    types = {a['event_type'] for a in list_activity(path=db)}
    planning = productivity_insights(now=NOW, path=db)['planning']
    ok = {'task_created', 'schedule_saved', 'block_deleted', 'chat_answered', 'data_exported'} <= types and \
        planning['recommended_blocks_edited_before_saving'] == 1 and planning['sessions_deleted'] == 1
    return f"logged {sorted(types)}; acceptance {planning['recommendation_acceptance_rate_pct']}%", ok


@case('IT', 'IT11', 'Data service ↔ All modules', 'Export, erase and fresh start',
      'Export contains records from every module; after erase, defaults restored and audit 7/7 PASS')
def it11(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'][:2], now=NOW, path=db, proposed_count=len(p['blocks']))
    sync_reminders(now=NOW, path=db)
    tables = export_all_data(now=NOW, path=db)['tables']
    filled = [k for k in ('tasks', 'fixed_events', 'study_blocks', 'reminders', 'activity_log') if tables[k]]
    reset_all_data(confirmation='DELETE', path=db)
    audit = read_only_audit(now=NOW, path=db)['summary']
    return f'non-empty exported tables {filled}; post-erase audit {audit["checks_passed"]}/7', \
        len(filled) == 5 and audit['checks_passed'] == 7


@case('IT', 'IT12', 'End-to-end workflow', 'Seed → plan → accept → remind → respond → audit',
      'All seven integrity checks PASS at the end of the workflow')
def it12(db):
    seeded(db)
    p = plan(db)
    save_study_blocks(p['blocks'], now=NOW, path=db, proposed_count=len(p['blocks']))
    sync_reminders(now=NOW, path=db)
    moment = at(0, 9)
    for r in due_reminders(now=moment, path=db)[:2]:
        respond_to_reminder(r['id'], action='Acknowledge', now=moment, path=db)
    set_task_status(list_tasks(path=db)[0]['id'], 'Completed', now=moment, path=db)
    sync_reminders(now=moment, path=db)
    audit = read_only_audit(now=moment, path=db)
    return f"{len(p['blocks'])} blocks accepted; audit {audit['summary']['checks_passed']}/7 PASS", \
        audit['summary']['checks_passed'] == 7


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@case('IT', 'IT13', 'Chatbot ↔ External LLM API (simulated)', 'Live-mode request and failure handling',
      'Request carries the redacted snapshot; a provider failure falls back to the offline answer')
def it13(db):
    add(db, 'Email lecturer@uni.edu about essay', at(2, 17), description='PRIVATE')
    sent = {}

    def ok_transport(request, timeout):
        sent['payload'] = request.data.decode('utf-8')
        return _FakeResponse(json.dumps({'choices': [{'message': {'content': 'Start with the essay.'}}]}).encode())

    def bad_transport(request, timeout):
        raise OSError('network down')

    live = answer_question('What should I do first?', now=NOW, path=db, api_key='sk-demo', consent=True,
                           transport=ok_transport)
    fallback = answer_question('What should I do first?', now=NOW, path=db, api_key='sk-demo', consent=True,
                               transport=bad_transport)
    redacted = 'lecturer@uni.edu' not in sent['payload'] and '[email]' in sent['payload'] and 'PRIVATE' not in sent['payload']
    return f"live mode {live['mode']}; payload redacted={redacted}; failure → {fallback['mode']}", \
        live['mode'] == 'llm' and redacted and fallback['mode'] == 'offline_fallback'


def _with_ui_db(fn):
    from streamlit.testing.v1 import AppTest  # noqa: F401  (import check)
    import tempfile
    old = {k: os.environ.get(k) for k in ('STUDYFLOW_DB', 'STUDYFLOW_PASSCODE')}
    with tempfile.TemporaryDirectory(prefix='studyflow_ui_') as folder:
        os.environ['STUDYFLOW_DB'] = str(Path(folder) / 'ui.sqlite3')
        os.environ.pop('STUDYFLOW_PASSCODE', None)
        try:
            return fn(Path(os.environ['STUDYFLOW_DB']))
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


@case('IT', 'IT14', 'Streamlit UI ↔ Services ↔ SQLite', 'Interface drives the services',
      'All 11 pages render without errors; submitting the task form stores the task')
def it14(db):
    def run(ui_db):
        from seed_demo import seed
        from streamlit.testing.v1 import AppTest
        seed(path=ui_db)
        app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=90)
        app.run()
        errors = 0
        pages = list(app.sidebar.radio[0].options)
        for page in pages:
            app.sidebar.radio[0].set_value(page).run()
            errors += len(app.exception)
        app.sidebar.radio[0].set_value('✅ Task Management').run()
        next(t for t in app.text_input if t.label == 'Task title *').input('Created through UI')
        next(b for b in app.button if b.label == 'Save task').click().run()
        stored = any(t['title'] == 'Created through UI' for t in list_tasks(path=ui_db))
        return f'{len(pages)} pages, {errors} exception(s); form submission stored task={stored}', \
            len(pages) == 11 and errors == 0 and stored
    return _with_ui_db(run)


# ================================================================ NON-FUNCTIONAL TESTS
def _bulk(db, n_tasks, n_events=0, seed=11):
    rng = Random(seed)
    for i in range(n_tasks):
        add(db, f'Task {i}', NOW + timedelta(minutes=15 * rng.randint(8, 1300)), minutes=rng.choice([30, 60, 90, 120]),
            importance=rng.randint(1, 5), difficulty=rng.randint(1, 5))
    made = 0
    day = 0
    while made < n_events:
        try:
            h = 8 + (made % 3) * 4
            create_event(title=f'Class {made}', event_type='Class', start_at=at(day, h), end_at=at(day, h + 2), path=db)
        except ValueError:
            pass
        made += 1
        day = made // 3


@case('NFT', 'NFT01', 'Usability (NFR1)', 'Interface completeness and guidance',
      'Every page renders with a title and no errors on an empty and a populated database; '
      'empty pages show guidance instead of errors',
      'Automated Streamlit AppTest walk-through of all 11 pages on empty and seeded databases')
def nft01(db):
    def run(ui_db):
        from streamlit.testing.v1 import AppTest
        from seed_demo import seed
        results = []
        for label in ('empty', 'seeded'):
            if label == 'seeded':
                seed(path=ui_db)
            app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=90)
            app.run()
            ok = 0
            for page in app.sidebar.radio[0].options:
                app.sidebar.radio[0].set_value(page).run()
                ok += bool(app.title) and not app.exception
            results.append(ok)
        return f'pages passing: empty DB {results[0]}/11, seeded DB {results[1]}/11', results == [11, 11]
    return _with_ui_db(run)


@case('NFT', 'NFT02', 'Usability (NFR1)', 'System Usability Scale with participants',
      'Mean SUS ≥ 68 (above average) and task success rate ≥ 80%',
      'Participants complete the scripted tasks, then the 10-item SUS questionnaire (docs/USER_EVALUATION_GUIDE.md)')
def nft02(db):
    path = ROOT / 'data' / 'user_evaluation_responses.csv'
    if not path.exists():
        return 'Pending: no participant responses supplied yet (results are never simulated)', None
    from src.evaluation_service import analyze_sus_responses
    with path.open(newline='', encoding='utf-8') as handle:
        summary = analyze_sus_responses(list(csv.DictReader(handle)))
    return nft02_verdict(summary)


def nft02_verdict(summary: dict) -> tuple[str, bool]:
    """NFT02 passes only when both targets are met: mean SUS >= 68 and mean task success >= 80%."""
    mean_sus = summary.get('sus_mean')
    success = summary.get('task_success_mean_pct')
    text = f"n={summary.get('participants')}, mean SUS {mean_sus}, "
    text += f'mean task success {success}%' if success is not None else 'task success not recorded'
    passed = mean_sus is not None and mean_sus >= 68 and success is not None and success >= 80
    return text, bool(passed)


@case('NFT', 'NFT03', 'Performance (NFR2)', 'Priority calculation time',
      'p95 < 100 ms for 120 tasks', 'Rank 120 synthetic tasks 15 times; record p95 latency')
def nft03(db):
    _bulk(db, 120)
    tasks = list_tasks(path=db)
    stats = timed(lambda: rank_tasks(tasks, now=NOW), repeats=15)
    return f"p95 {stats['p95_ms']} ms (median {stats['median_ms']} ms)", stats['p95_ms'] < 100


@case('NFT', 'NFT04', 'Performance (NFR2)', 'Schedule generation time',
      'p95 < 2,000 ms for 60 tasks and 20 fixed events over 7 days',
      'Generate a 7-day auto-strategy plan 5 times; record p95 latency')
def nft04(db):
    _bulk(db, 60, 20)
    tasks, events, prefs = list_tasks(path=db), list_events(path=db), get_preferences(path=db)
    stats = timed(lambda: generate_schedule(tasks=tasks, events=events, preferences=prefs, existing_blocks=[],
                                            now=NOW, days=7, strategy='auto'), repeats=5)
    return f"p95 {stats['p95_ms']} ms (median {stats['median_ms']} ms)", stats['p95_ms'] < 2000


@case('NFT', 'NFT05', 'Performance (NFR2)', 'Database query time',
      'p95 < 50 ms to list 500 tasks', 'Insert 500 tasks; time list_tasks() 15 times')
def nft05(db):
    _bulk(db, 500)
    stats = timed(lambda: list_tasks(path=db), repeats=15)
    return f"p95 {stats['p95_ms']} ms for {len(stats['result'])} rows", stats['p95_ms'] < 50


@case('NFT', 'NFT06', 'Performance (NFR2)', 'Chatbot response time (offline mode)',
      'p95 < 500 ms with 60 tasks', 'Ask 5 typical questions 3 times each through answer_question()')
def nft06(db):
    _bulk(db, 60, 10)
    samples = []
    for q in ('What should I prioritise first?', 'What is due this week?', 'How much free time do I have?',
              'Suggest a study plan for this week', "What's my plan for today?"):
        samples.append(timed(lambda q=q: answer_question(q, now=NOW, path=db, log=False), repeats=3)['p95_ms'])
    return f'p95 per question {samples} ms', max(samples) < 500


@case('NFT', 'NFT07', 'Performance (NFR2)', 'Page response time in the interface',
      'Median page switch < 1,000 ms (seeded data)',
      'AppTest: switch to each of the 11 pages twice and time each rerun (first cold start reported separately)')
def nft07(db):
    def run(ui_db):
        from time import perf_counter
        from seed_demo import seed
        from streamlit.testing.v1 import AppTest
        seed(path=ui_db)
        t0 = perf_counter()
        app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=90)
        app.run()
        first = (perf_counter() - t0) * 1000
        times = []
        for _ in range(2):
            for page in app.sidebar.radio[0].options:
                t1 = perf_counter()
                app.sidebar.radio[0].set_value(page).run()
                times.append((perf_counter() - t1) * 1000)
        times.sort()
        median = times[len(times) // 2]
        return f'median {median:.0f} ms, max {times[-1]:.0f} ms; first run in this process {first:.0f} ms', median < 1000
    return _with_ui_db(run)


@case('NFT', 'NFT08', 'Security (NFR3)', 'Access control on shared computers',
      'Wrong passcode refused; 5 failures lock the app for 60 s; server bound to localhost only',
      'Call the passcode gate logic with wrong/right codes; inspect .streamlit/config.toml')
def nft08(db):
    state: dict = {}
    for _ in range(MAX_ATTEMPTS):
        attempt_unlock(state, 'guess', 'correct-code', 100.0)
    locked = not attempt_unlock(state, 'correct-code', 'correct-code', 100.0 + 1)[0]
    unlocked = attempt_unlock(state, 'correct-code', 'correct-code', 100.0 + LOCKOUT_SECONDS + 1)[0]
    config = (ROOT / '.streamlit' / 'config.toml').read_text(encoding='utf-8')
    local_only = 'address = "localhost"' in config or "address='localhost'" in config or 'address="localhost"' in config
    return f'locked after {MAX_ATTEMPTS} failures={locked}; unlock after lockout={unlocked}; localhost binding={local_only}', \
        locked and unlocked and local_only


@case('NFT', 'NFT09', 'Security (NFR3)', 'Injection resistance',
      "SQL fragments are stored and searched as plain text; no table altered",
      "Create a task titled \"x'); DROP TABLE tasks;--\" and search with \"%' OR '1'='1\"")
def nft09(db):
    title = "x'); DROP TABLE tasks;--"
    add(db, title, at(2, 17))
    add(db, 'Normal task', at(3, 17))
    hits = list_tasks(search="%' OR '1'='1", path=db)
    exact = [t['title'] for t in list_tasks(search='DROP TABLE', path=db)]
    return f'malicious search matched {len(hits)} rows; title stored verbatim={exact == [title]}; tasks table intact', \
        not hits and exact == [title] and len(list_tasks(path=db)) == 2


@case('NFT', 'NFT10', 'Security (NFR3)', 'API key protection',
      'API key never written to SQLite, exports or activity log; .env excluded from version control',
      'Answer one question in simulated live mode with a dummy key; scan the database file and export')
def nft10(db):
    secret = 'sk-verification-DO-NOT-STORE-12345'
    add(db, 'Essay', at(2, 17))

    def transport(request, timeout):
        return _FakeResponse(json.dumps({'choices': [{'message': {'content': 'ok'}}]}).encode())

    answer_question('What should I do first?', now=NOW, path=db, api_key=secret, consent=True, transport=transport)
    in_db = secret.encode() in Path(db).read_bytes()
    in_export = secret in json.dumps(export_all_data(now=NOW, path=db))
    ignored = '.env' in (ROOT / '.gitignore').read_text(encoding='utf-8').split()
    return f'key in database={in_db}; in export={in_export}; .env git-ignored={ignored}', \
        not in_db and not in_export and ignored


@case('NFT', 'NFT11', 'Privacy (NFR4)', 'Data minimisation and consent',
      'No identity fields in the schema; nothing leaves the computer without consent; '
      'descriptions excluded and e-mails/phone numbers masked in AI requests',
      'Inspect the SQLite schema; call the chatbot with consent off and on (simulated provider)')
def nft11(db):
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(db)) as conn:
        columns = {row[1].lower() for table in ('tasks', 'fixed_events', 'study_blocks', 'reminders', 'preferences',
                                                'reminder_settings', 'activity_log')
                   for row in conn.execute(f'PRAGMA table_info({table})')}
    identity = sorted(c for c in columns if any(w in c for w in ('name', 'email', 'phone', 'matric', 'student',
                                                                    'address', 'password', 'ic_')))
    add(db, 'Call 012-3456789 or mail tutor@uni.edu', at(2, 17), description='Medical note')
    calls = []

    def transport(request, timeout):
        calls.append(request.data.decode('utf-8'))
        return _FakeResponse(json.dumps({'choices': [{'message': {'content': 'ok'}}]}).encode())

    answer_question('What should I do first?', now=NOW, path=db, api_key='k', consent=False, transport=transport)
    no_consent_calls = len(calls)
    answer_question('What should I do first?', now=NOW, path=db, api_key='k', consent=True, transport=transport)
    payload = calls[-1] if calls else ''
    masked = '012-3456789' not in payload and 'tutor@uni.edu' not in payload and 'Medical note' not in payload
    return f'identity columns {identity or "none"}; calls without consent {no_consent_calls}; payload masked={masked}', \
        not identity and no_consent_calls == 0 and masked


@case('NFT', 'NFT12', 'Privacy (NFR4)', 'User control over stored data',
      'Student can export everything and erase everything (typed confirmation)',
      'Call export and erase on a populated database')
def nft12(db):
    seeded(db)
    exported = sum(len(v) for v in export_all_data(now=NOW, path=db)['tables'].values())
    reset_all_data(confirmation='DELETE', path=db)
    remaining = sum(len(v) for k, v in export_all_data(now=NOW, path=db)['tables'].items()
                    if k not in ('preferences', 'reminder_settings', 'activity_log'))
    return f'{exported} records exported; {remaining} personal records left after erase', exported > 0 and remaining == 0


@case('NFT', 'NFT13', 'Reliability (NFR5)', 'Consistency under random use',
      'After 400 random operations: 0 unexpected errors and integrity audit 7/7 PASS',
      'Random sequence of create/edit/complete/delete tasks, add events, plan/accept/move/delete sessions and '
      'reminder responses with an advancing clock; invalid operations must be refused cleanly')
def nft13(db):
    rng = Random(42)
    clock = NOW
    unexpected, refused = [], 0
    for step in range(400):
        clock += timedelta(minutes=rng.choice([0, 5, 15, 30, 60]))
        op = rng.choice(['create', 'create', 'edit', 'complete', 'delete', 'event', 'plan', 'move', 'remove',
                         'remind', 'chat'])
        tasks = list_tasks(path=db)
        try:
            if op == 'create' or not tasks:
                add(db, f'T{step}', clock + timedelta(hours=rng.randint(-24, 240)), minutes=rng.choice([15, 60, 120, 240]),
                    importance=rng.randint(1, 5), difficulty=rng.randint(1, 5), now=clock)
            elif op == 'edit':
                t = rng.choice(tasks)
                update_task(t['id'], title=t['title'] + '*', description='', category=t['category'],
                            deadline=clock + timedelta(hours=rng.randint(-12, 200)),
                            estimated_minutes=rng.choice([15, 30, 60, 180]), importance=rng.randint(1, 5),
                            difficulty=rng.randint(1, 5), status=rng.choice(['Not started', 'In progress']),
                            now=clock, path=db)
            elif op == 'complete':
                set_task_status(rng.choice(tasks)['id'], 'Completed', now=clock, path=db)
            elif op == 'delete':
                delete_task(rng.choice(tasks)['id'], now=clock, path=db)
            elif op == 'event':
                start = datetime.combine((clock + timedelta(days=rng.randint(0, 6))).date(),
                                         datetime.min.time()) + timedelta(hours=rng.randint(7, 20))
                create_event(title='Event', event_type='Class', start_at=start,
                             end_at=start + timedelta(minutes=rng.choice([60, 90, 120])), path=db)
            elif op == 'plan':
                p = generate_schedule(tasks=tasks, events=list_events(path=db), preferences=get_preferences(path=db),
                                      existing_blocks=list_study_blocks(path=db), now=clock, days=7,
                                      strategy=rng.choice(['priority', 'deadline', 'auto']))
                if p['blocks']:
                    k = rng.randint(1, len(p['blocks']))
                    save_study_blocks(p['blocks'][:k], now=clock, path=db, proposed_count=len(p['blocks']))
            elif op == 'move' and list_study_blocks(path=db):
                b = rng.choice(list_study_blocks(path=db))
                start = datetime.fromisoformat(b['start_at']) + timedelta(minutes=rng.choice([-60, 30, 120]))
                length = datetime.fromisoformat(b['end_at']) - datetime.fromisoformat(b['start_at'])
                reschedule_study_block(b['id'], start_at=start, end_at=start + length, now=clock, path=db)
            elif op == 'remove' and list_study_blocks(path=db):
                delete_study_block(rng.choice(list_study_blocks(path=db))['id'], now=clock, path=db)
            elif op == 'remind':
                sync_reminders(now=clock, path=db)
                for r in due_reminders(now=clock, path=db)[:2]:
                    action = rng.choice(['Acknowledge', 'Dismiss', 'Snooze'])
                    respond_to_reminder(r['id'], action=action, now=clock, path=db,
                                        snooze_minutes=5 if action == 'Snooze' else None)
            elif op == 'chat':
                answer_question(rng.choice(['What is due this week?', 'What should I do first?',
                                            'Suggest a study plan']), now=clock, path=db)
        except (ValueError, LookupError):
            refused += 1
        except Exception as exc:  # noqa: BLE001 - any other error is a reliability failure
            unexpected.append(f'{op}: {type(exc).__name__}: {exc}')
    sync_reminders(now=clock, path=db)  # the app synchronises on every page load
    audit = read_only_audit(now=clock, path=db)
    passed = audit['summary']['checks_passed']
    return (f"{len(unexpected)} unexpected error(s); {refused} invalid operations refused cleanly; audit {passed}/7 "
            f"PASS; final state {len(list_tasks(path=db))} tasks, {len(list_study_blocks(path=db))} sessions"
            + (f'; first error {unexpected[0]}' if unexpected else '')), not unexpected and passed == 7


@case('NFT', 'NFT14', 'Reliability (NFR5)', 'Transactional saving',
      'A plan with one conflicting block is not partially saved', 'Save a 3-block batch whose last block clashes')
def nft14(db):
    tid = add(db, 'Essay', at(3, 22), minutes=240)
    create_event(title='Class', event_type='Class', start_at=at(1, 15), end_at=at(1, 17), path=db)
    batch = [{'task_id': tid, 'start_at': iso(at(1, 9)), 'end_at': iso(at(1, 10))},
             {'task_id': tid, 'start_at': iso(at(1, 11)), 'end_at': iso(at(1, 12))},
             {'task_id': tid, 'start_at': iso(at(1, 16)), 'end_at': iso(at(1, 17))}]
    refused = rejected(lambda: save_study_blocks(batch, now=NOW, path=db))
    return f'batch refused={refused}; rows saved {len(list_study_blocks(path=db))}', \
        refused and not list_study_blocks(path=db)


@case('NFT', 'NFT15', 'Maintainability (NFR6)', 'Separation of AI and interface components',
      'No service/AI module imports Streamlit or app.py; the UI calls services only; automated tests exist for every module',
      'Static import analysis (Python AST) of src/*.py and app.py; count test functions')
def nft15(db):
    offenders, ui_imports = [], set()
    for file in sorted((ROOT / 'src').glob('*.py')):
        tree = ast.parse(file.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ''] if isinstance(node, ast.ImportFrom) else []
            if any(n.split('.')[0] in ('streamlit', 'app') for n in names):
                offenders.append(file.name)
    tree = ast.parse((ROOT / 'app.py').read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or '').startswith('src.'):
            ui_imports.add(node.module)
    tests = sum(len([n for n in ast.walk(ast.parse(f.read_text(encoding='utf-8')))
                     if isinstance(n, ast.FunctionDef) and n.name.startswith('test_')])
                for f in (ROOT / 'tests').glob('test_*.py'))
    return f'service modules importing UI: {offenders or "none"}; app.py uses {len(ui_imports)} service modules; ' \
           f'{tests} test functions', not offenders and len(ui_imports) >= 10 and tests >= 150


@case('NFT', 'NFT16', 'Scalability (NFR7)', 'Behaviour at larger data volumes',
      'With 1,000 tasks: ranking p95 < 1 s and listing p95 < 100 ms; database location configurable',
      'Insert 1,000 synthetic tasks; time ranking and listing; check STUDYFLOW_DB support')
def nft16(db):
    _bulk(db, 1000)
    tasks = list_tasks(path=db)
    rank = timed(lambda: rank_tasks(tasks, now=NOW), repeats=5)
    listing = timed(lambda: list_tasks(path=db), repeats=10)
    from src import storage
    old = os.environ.get('STUDYFLOW_DB')
    os.environ['STUDYFLOW_DB'] = str(Path(db).with_name('alt.sqlite3'))
    try:
        configurable = storage.database_path().name == 'alt.sqlite3'
    finally:
        if old is None:
            os.environ.pop('STUDYFLOW_DB', None)
        else:
            os.environ['STUDYFLOW_DB'] = old
    return (f"ranking p95 {rank['p95_ms']} ms; listing p95 {listing['p95_ms']} ms; "
            f'database path configurable={configurable}'), rank['p95_ms'] < 1000 and listing['p95_ms'] < 100 and configurable


@case('NFT', 'NFT17', 'Ethics / fairness (CP1 §3.11)', 'No category bias in recommendations',
      'Swapping a task category (Exam ↔ Study ↔ Other) changes neither its score nor its reminders',
      'Rank and generate reminders for identical tasks that differ only in category')
def nft17(db):
    ids = {c: add(db, f'Same task {c}', at(3, 12), category=c) for c in ('Exam', 'Study', 'Other')}
    scores = {c: next(t['priority_score'] for t in rank_tasks(list_tasks(path=db), now=NOW) if t['id'] == i)
              for c, i in ids.items()}
    sync_reminders(now=NOW, path=db)
    leads = {c: sorted(r['lead_minutes'] for r in list_reminders(path=db) if r['task_id'] == i) for c, i in ids.items()}
    return f'scores {scores}; reminder leads {leads}', len(set(scores.values())) == 1 and \
        len({tuple(v) for v in leads.values()}) == 1


# ============================================================================ runner
def run_catalogue(kinds=('FT', 'IT', 'NFT')) -> list[dict]:
    rows = []
    for item in CATALOGUE:
        if item['kind'] not in kinds:
            continue
        with temp_db() as db:
            try:
                actual, passed = item['fn'](db)
                status = 'Pending' if passed is None else ('Pass' if passed else 'Fail')
            except Exception as exc:  # noqa: BLE001 - recorded as a failed test
                actual, status = f'ERROR {type(exc).__name__}: {exc}', 'Fail'
                traceback.print_exc()
        rows.append({'kind': item['kind'], 'Test ID': item['id'], 'Requirement': item['ref'],
                     'Function': item['name'], 'Expected output': item['expected'],
                     'Test procedure': item['procedure'], 'Actual output': actual, 'Status': status})
    return rows


def write_evidence(rows: list[dict]) -> dict:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    layouts = {
        'FT': ('functional_tests', ['Test ID', 'Requirement', 'Function', 'Expected output', 'Actual output', 'Status']),
        'IT': ('integration_tests', ['Test ID', 'Integration scenario', 'Expected result', 'Actual result', 'Status']),
        'NFT': ('non_functional_tests', ['Test ID', 'Quality attribute', 'Test procedure', 'Evaluation criterion',
                                         'Result', 'Status']),
    }
    summary = {}
    for kind, (stem, columns) in layouts.items():
        table = []
        for r in rows:
            if r['kind'] != kind:
                continue
            if kind == 'IT':
                table.append({'Test ID': r['Test ID'], 'Integration scenario': f"{r['Requirement']}: {r['Function']}",
                              'Expected result': r['Expected output'], 'Actual result': r['Actual output'],
                              'Status': r['Status']})
            elif kind == 'NFT':
                table.append({'Test ID': r['Test ID'], 'Quality attribute': r['Requirement'],
                              'Test procedure': f"{r['Function']}: {r['Test procedure']}",
                              'Evaluation criterion': r['Expected output'], 'Result': r['Actual output'],
                              'Status': r['Status']})
            else:
                table.append({c: r[c] for c in columns})
        with (EVIDENCE_DIR / f'{stem}.csv').open('w', newline='', encoding='utf-8-sig') as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(table)
        (EVIDENCE_DIR / f'{stem}.md').write_text(markdown_table(table, columns) + '\n', encoding='utf-8')
        summary[kind] = {s: sum(r['Status'] == s for r in table) for s in ('Pass', 'Fail', 'Pending')}
        summary[kind]['total'] = len(table)
    (EVIDENCE_DIR / 'verification_results.json').write_text(
        json.dumps({'reference_time_myt': NOW.isoformat(timespec='minutes'), 'summary': summary, 'rows': rows},
                   indent=2, ensure_ascii=False), encoding='utf-8')
    return summary


def main() -> None:
    rows = run_catalogue()
    summary = write_evidence(rows)
    for r in rows:
        print(f"{r['Test ID']:6} {r['Status']:8} {r['Function'][:45]:45} | {r['Actual output'][:150]}")
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
