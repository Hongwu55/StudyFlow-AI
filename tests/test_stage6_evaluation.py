"""Stage 6 SUS, audit, and cross-feature integration regression."""
from __future__ import annotations

from datetime import datetime,timedelta,time
import pytest

from src.storage import init_db,db_connection
from src.task_service import create_task, get_task, list_tasks, set_task_status
from src.event_service import create_event,list_events
from src.preference_service import set_preferences,get_preferences
from src.priority_service import rank_tasks
from src.scheduling_service import generate_schedule,save_study_blocks,list_study_blocks
from src.reminder_service import sync_reminders,list_reminders
from src.chatbot_service import answer_question, confirm_status_action
from src.evaluation_service import sus_score, analyze_sus_responses,read_only_audit
from evaluation.stage_demos.demo_stage6 import run_demo,NOW


def make_task(db_path, title='Test report', deadline=None, minutes=60):
    return create_task(title=title,category='Assignment',
                       deadline=deadline or NOW+timedelta(days=2),
                       estimated_minutes=minutes,importance=5,difficulty=4,path=db_path)


def test_sus_best_possible():
    assert sus_score([5,1,5,1,5,1,5,1,5,1])==100.0


def test_sus_worst_possible():
    assert sus_score([1,5,1,5,1,5,1,5,1,5])==0.0


def test_sus_neutral():
    assert sus_score([3]*10)==50.0


@pytest.mark.parametrize('values', [[],[3]*9,[3]*11,[0]*10,[6]*10,[True]*10,[2.5]*10])
def test_sus_invalid(values):
    with pytest.raises(ValueError):
        sus_score(values)


def test_real_sus_summary_without_identity():
    row1={f'SUS{i}':('5' if i%2 else '1') for i in range(1,11)}
    row1.update({'participant_code':'P1','feedback':'private remark','usefulness_1to5':'4','task_success_pct':'100',
                 'confidence_before_1to5':'2','confidence_after_1to5':'4'})
    row2={f'SUS{i}':'3' for i in range(1,11)}
    row2.update({'participant_code':'P2','feedback':'another remark','usefulness_1to5':'3',
                 'confidence_before_1to5':'2','confidence_after_1to5':'3'})
    summary=analyze_sus_responses([row1,row2])
    assert summary['sus_mean']==75.0
    assert summary['participants']==2
    assert summary['task_success_mean_pct']==100.0
    assert summary['confidence_mean_difference']==1.5
    assert 'P1' not in str(summary) and 'private remark' not in str(summary)


def test_bad_sus_row_reported_by_number():
    row={f'SUS{i}':'4' for i in range(1,11)}
    row['SUS4']='invalid'
    with pytest.raises(ValueError,match='row 1'):
        analyze_sus_responses([row])


def test_no_participants_not_fabricated():
    with pytest.raises(ValueError, match='No participant'):
        analyze_sus_responses([])


def test_optional_out_of_range_refused():
    row={f'SUS{i}':'3' for i in range(1,11)}
    row['task_success_pct']='120'
    with pytest.raises(ValueError,match='task_success_pct'):
        analyze_sus_responses([row])


def test_read_only_audit_empty_database(db_path):
    audit=read_only_audit(now=NOW,path=db_path)
    assert audit['summary']['checks_passed']==audit['summary']['checks_total']==7
    assert audit['summary']['total']==0


def test_audit_does_not_modify_database(db_path):
    task=make_task(db_path)
    with db_connection(db_path) as conn:
        before=conn.total_changes
        count_before=conn.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]
    audit=read_only_audit(now=NOW,path=db_path)
    with db_connection(db_path) as conn:
        count_after=conn.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]
    assert audit['summary']['active']==1
    assert count_before==count_after
    assert get_task(task,path=db_path)['status']=='Not started'


def test_audit_flags_conflicting_study_session(db_path):
    tid=make_task(db_path)
    event_id=create_event(title='Class',event_type='Class',start_at=NOW+timedelta(hours=1),
                          end_at=NOW+timedelta(hours=2),path=db_path)
    # Deliberately inject invalid data; normal saving forbids this.
    with db_connection(db_path) as conn:
        conn.execute('INSERT INTO study_blocks(task_id,start_at,end_at,created_at) VALUES (?,?,?,?)',
                     (tid,(NOW+timedelta(hours=1,minutes=20)).isoformat(timespec='minutes'),
                      (NOW+timedelta(hours=1,minutes=50)).isoformat(timespec='minutes'),NOW.isoformat()))
    audit=read_only_audit(now=NOW,path=db_path)
    assert next(x for x in audit['checks'] if x['test_id']=='SYS04')['status']=='FAIL'
    assert str(event_id) in str(audit['issues'])


def test_integrated_flow(db_path):
    set_preferences(study_start=time(8),study_end=time(20),break_minutes=15,path=db_path)
    first=make_task(db_path,'Integration report',minutes=120)
    make_task(db_path,'Secondary reading',deadline=NOW+timedelta(days=4),minutes=30)
    create_event(title='Lecture',event_type='Class',start_at=NOW+timedelta(hours=1),
                 end_at=NOW+timedelta(hours=3),path=db_path)
    ranked=rank_tasks(list_tasks(path=db_path),now=NOW)
    assert ranked[0]['id']==first
    plan=generate_schedule(tasks=list_tasks(path=db_path),events=list_events(path=db_path),
                           preferences=get_preferences(path=db_path),existing_blocks=[],now=NOW)
    assert plan['allocation_percent']==100.0
    accepted=save_study_blocks(plan['blocks'],now=NOW,path=db_path)
    assert accepted>0 and len(list_study_blocks(path=db_path))==accepted
    reminders=sync_reminders(now=NOW,path=db_path)
    assert reminders['created']>0
    answer=answer_question('What should I prioritize first?',now=NOW,path=db_path)
    assert answer['mode']=='offline' and 'Integration report' in answer['text']
    proposed=answer_question(f'Mark task #{first} complete',now=NOW,path=db_path)
    assert proposed['mode']=='confirmation' and get_task(first,path=db_path)['status']!='Completed'
    confirm_status_action(proposed['proposal'],now=NOW,path=db_path)
    sync_reminders(now=NOW,path=db_path)
    assert get_task(first,path=db_path)['status']=='Completed'
    assert all(r['status'] not in ('Pending','Snoozed') for r in list_reminders(path=db_path) if r['task_id']==first)
    audit=read_only_audit(now=NOW,path=db_path)
    assert audit['summary']['checks_passed']==audit['summary']['checks_total'],audit['issues']


def test_reproducible_synthetic_scenario():
    result=run_demo()
    assert result['evidence_type'].startswith('SYNTHETIC')
    assert result['checks_passed_after']==result['checks_total']
    assert result['completed_only_after_confirmation'] is True


def test_before_after_confidence_only_uses_paired_responses():
    base={f'SUS{i}':'3' for i in range(1,11)}
    a={**base,'confidence_before_1to5':'1','confidence_after_1to5':''}
    b={**base,'confidence_before_1to5':'','confidence_after_1to5':'5'}
    c={**base,'confidence_before_1to5':'2','confidence_after_1to5':'4'}
    out=analyze_sus_responses([a,b,c])
    assert out['confidence_paired_n']==1
    assert out['confidence_mean_difference']==2.0
