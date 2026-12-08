"""Independent Stage 3 schedule-generation and persistence tests."""
from datetime import datetime, timedelta, time
import pytest

from src.task_service import create_task, set_task_status, update_task, delete_task, get_task, list_tasks
from src.event_service import create_event, list_events
from src.preference_service import get_preferences, set_preferences
from src.scheduling_service import (
    generate_schedule, save_study_blocks, list_study_blocks,
    delete_study_block, reschedule_study_block,
)

NOW = datetime(2026, 12, 1, 8, 0)


def task(db_path, title='Write essay', deadline=None, duration=120, importance=5):
    return create_task(title=title, description='', category='Assignment',
                       deadline=deadline or NOW + timedelta(days=2),
                       estimated_minutes=duration, importance=importance,
                       difficulty=3, path=db_path)


def plan(db_path, now=NOW, **kwargs):
    return generate_schedule(tasks=list_tasks(path=db_path), events=list_events(path=db_path),
                             preferences=get_preferences(path=db_path),
                             existing_blocks=list_study_blocks(path=db_path),
                             now=now, **kwargs)


def test_empty_schedule(db_path):
    output=plan(db_path)
    assert output['blocks']==[] and output['unscheduled']==[]
    assert output['allocation_percent']==100.0


def test_priority_and_availability(db_path):
    early=task(db_path,'Urgent essay',deadline=NOW+timedelta(hours=12),duration=60)
    task(db_path,'Next week',deadline=NOW+timedelta(days=5),duration=60,importance=1)
    blocks=plan(db_path)['blocks']
    assert len(blocks)==2
    assert blocks[0]['task_id']==early and blocks[0]['start_at']=='2026-12-01T08:00'
    assert blocks[1]['start_at']>blocks[0]['start_at']


def test_fixed_events_and_study_hours(db_path):
    set_preferences(study_start=time(9),study_end=time(17),break_minutes=15,path=db_path)
    create_event(title='Lecture', event_type='Class',start_at=datetime(2026,12,1,9),
                 end_at=datetime(2026,12,1,12),path=db_path)
    task(db_path,duration=60)
    blocks=plan(db_path)['blocks']
    assert blocks[0]['start_at']=='2026-12-01T12:15'      # version 1.9: 15 minutes kept free after the class
    assert blocks[0]['end_at']=='2026-12-01T13:15'
    set_preferences(study_start=time(9),study_end=time(17),break_minutes=15,event_gap_minutes=0,path=db_path)
    assert plan(db_path)['blocks'][0]['start_at']=='2026-12-01T12:00'


def test_breaks_between_chunks(db_path):
    set_preferences(study_start=time(9),study_end=time(17),break_minutes=30,path=db_path)
    task(db_path,duration=120)
    blocks=plan(db_path,max_block_minutes=60)['blocks']
    assert len(blocks)==2
    assert blocks[0]['start_at']=='2026-12-01T09:00'
    assert blocks[1]['start_at']=='2026-12-01T10:30'


def test_broken_task_into_blocks(db_path):
    task(db_path,duration=125)
    blocks=plan(db_path,max_block_minutes=60)['blocks']
    assert [b['duration_minutes'] for b in blocks]==[60,60,5]
    assert sum(b['duration_minutes'] for b in blocks)==125


def test_same_day_deadline(db_path):
    task(db_path,deadline=datetime(2026,12,1,10),duration=240)
    output=plan(db_path)
    assert output['allocated_minutes']==105
    assert output['unscheduled'][0]['remaining_minutes']==135


def test_overdue_is_not_scheduled(db_path):
    task(db_path,deadline=NOW-timedelta(hours=1))
    output=plan(db_path)
    assert not output['blocks']
    assert 'already passed' in output['unscheduled'][0]['reason']


def test_no_availability(db_path):
    set_preferences(study_start=time(9),study_end=time(10),break_minutes=15,path=db_path)
    task(db_path,deadline=datetime(2026,12,1,9,30),duration=45)
    output=plan(db_path)
    assert output['allocated_minutes']==30
    assert output['unscheduled'][0]['remaining_minutes']==15


def test_schedule_saving_and_no_duplicates(db_path):
    tid=task(db_path)
    first=plan(db_path,max_block_minutes=60)
    save_study_blocks(first['blocks'],path=db_path,now=NOW)
    second=plan(db_path)
    assert second['blocks']==[]
    assert len(list_study_blocks(path=db_path))==2
    with pytest.raises(ValueError,match='conflict'):
        save_study_blocks(first['blocks'],path=db_path,now=NOW)


def test_future_blocks_not_overbooked(db_path):
    task(db_path,duration=90)
    planned=plan(db_path)['blocks']
    save_study_blocks(planned,path=db_path,now=NOW)
    with pytest.raises(ValueError):
        save_study_blocks([{'task_id':planned[0]['task_id'],
                           'start_at':NOW+timedelta(hours=6),
                           'end_at':NOW+timedelta(hours=6,minutes=30)}],path=db_path,now=NOW)


def test_event_conflicts_with_saved_blocks(db_path):
    task(db_path,duration=60)
    blocks=plan(db_path)['blocks']
    save_study_blocks(blocks,path=db_path,now=NOW)
    with pytest.raises(ValueError,match='saved study block'):
        create_event(title='Class',event_type='Class',start_at=NOW+timedelta(minutes=10),
                     end_at=NOW+timedelta(minutes=40),path=db_path)


def test_modify_saved_block_and_delete(db_path):
    task(db_path,duration=60)
    planned=plan(db_path)['blocks']
    save_study_blocks(planned,path=db_path,now=NOW)
    old=list_study_blocks(path=db_path)[0]
    reschedule_study_block(old['id'],start_at=NOW+timedelta(hours=4),
                           end_at=NOW+timedelta(hours=5),now=NOW,path=db_path)
    assert list_study_blocks(path=db_path)[0]['start_at']=='2026-12-01T12:00'
    delete_study_block(old['id'],path=db_path)
    assert list_study_blocks(path=db_path)==[]


def test_save_is_all_or_nothing(db_path):
    tid=task(db_path,duration=120)
    blocks=[{'task_id':tid,'start_at':NOW,'end_at':NOW+timedelta(hours=1)},
            {'task_id':tid,'start_at':NOW+timedelta(minutes=30),'end_at':NOW+timedelta(hours=1,minutes=30)}]
    with pytest.raises(ValueError):
        save_study_blocks(blocks,now=NOW,path=db_path)
    assert list_study_blocks(path=db_path)==[]


def test_edit_task_rejects_invalidated_study_blocks(db_path):
    tid=task(db_path,duration=90)
    p=plan(db_path)['blocks']
    save_study_blocks(p,now=NOW,path=db_path)
    with pytest.raises(ValueError,match='smaller than'):
        update_task(tid,title='Write essay',description='',category='Assignment',
                    deadline=NOW+timedelta(days=2),estimated_minutes=30,
                    importance=5,difficulty=3,status='Not started',now=NOW,path=db_path)
    with pytest.raises(ValueError,match='precedes'):
        update_task(tid,title='Write essay',description='',category='Assignment',
                    deadline=NOW+timedelta(minutes=30),estimated_minutes=90,
                    importance=5,difficulty=3,status='Not started',now=NOW,path=db_path)


def test_complete_task_releases_future_blocks(db_path):
    tid=task(db_path,deadline=datetime(2030,12,1),duration=30)
    now = datetime(2030,11,30)
    p=plan(db_path,now=now)['blocks']
    save_study_blocks(p,now=now,path=db_path)
    assert list_study_blocks(path=db_path)
    set_task_status(tid,'Completed',now=now,path=db_path)
    assert not list_study_blocks(path=db_path)


def test_delete_task_cascades_blocks(db_path):
    tid=task(db_path)
    p=plan(db_path)['blocks']
    save_study_blocks(p,now=NOW,path=db_path)
    delete_task(tid,path=db_path)
    assert not list_study_blocks(path=db_path)


def test_excludes_completed_tasks(db_path):
    task(db_path,title='Done',deadline=NOW+timedelta(days=1),duration=30)
    set_task_status(1,'Completed',now=NOW,path=db_path)
    assert plan(db_path)['blocks']==[]


@pytest.mark.parametrize('days,minutes',[(0,90),(15,90),(7,10),(7,241),(True,90)])
def test_invalid_horizon_or_chunk(db_path,days,minutes):
    with pytest.raises(ValueError):
        plan(db_path,days=days,max_block_minutes=minutes)


def test_scheduled_determinism(db_path):
    task(db_path,duration=60)
    p=plan(db_path)
    assert p==plan(db_path)


def test_reschedule_conflict_rejected(db_path):
    tid=task(db_path,duration=60)
    p=plan(db_path)['blocks']
    save_study_blocks(p,now=NOW,path=db_path)
    block=list_study_blocks(path=db_path)[0]
    create_event(title='Class',event_type='Class',start_at=NOW+timedelta(hours=2),
                 end_at=NOW+timedelta(hours=3),path=db_path)
    with pytest.raises(ValueError,match='conflict'):
        reschedule_study_block(block['id'], start_at=NOW+timedelta(hours=2),
                               end_at=NOW+timedelta(hours=3),now=NOW,path=db_path)


def test_stale_preview_rejected_at_save(db_path):
    task(db_path,duration=60)
    p=plan(db_path)['blocks']
    with pytest.raises(ValueError,match='past'):
        save_study_blocks(p,now=NOW+timedelta(days=1),path=db_path)


def test_existing_study_blocks_respected(db_path):
    task(db_path,title='First',duration=60)
    first=plan(db_path)['blocks']
    save_study_blocks(first,now=NOW,path=db_path)
    task(db_path,title='Second',duration=60)
    second=plan(db_path)['blocks']
    assert second
    assert second[0]['start_at']>first[0]['end_at']


def test_manual_adjustment_outside_study_window_rejected(db_path):
    task(db_path,duration=60)
    p=plan(db_path)['blocks'][0]
    with pytest.raises(ValueError,match='study window'):
        save_study_blocks([{'task_id':p['task_id'],'start_at':datetime(2026,12,1,22),
                            'end_at':datetime(2026,12,1,23)}],now=NOW,path=db_path)
