from datetime import datetime,timedelta
import pytest
from src.task_service import create_task,get_task,list_tasks,update_task,delete_task,set_task_status,calculate_metrics

DUE=datetime(2026,11,15,17,0)

def add(db_path,**overrides):
    attrs=dict(title='Software Engineering assignment',description='Write documentation',
               category='Assignment',deadline=DUE,estimated_minutes=120,
               importance=5,difficulty=4)
    attrs.update(overrides)
    return create_task(path=db_path,**attrs)


def test_create_and_read_persist(db_path):
    task_id=add(db_path)
    task=get_task(task_id,path=db_path)
    assert task['title']=='Software Engineering assignment'
    assert task['estimated_minutes']==120
    assert task['deadline']=='2026-11-15T17:00'
    assert len(list_tasks(path=db_path))==1


def test_edit_task_updates_fields(db_path):
    task_id=add(db_path)
    update_task(task_id,title='Updated title',description='',category='Project',deadline=DUE+timedelta(days=1),
                estimated_minutes=45,importance=2,difficulty=3,status='In progress',path=db_path)
    task=get_task(task_id,path=db_path)
    assert (task['title'],task['status'],task['importance'])==('Updated title','In progress',2)


def test_complete_reopen_and_timestamp(db_path):
    task_id=add(db_path)
    set_task_status(task_id,'Completed',path=db_path)
    task=get_task(task_id,path=db_path)
    assert task['completed_at'] and task['status']=='Completed'
    set_task_status(task_id,'Not started',path=db_path)
    assert get_task(task_id,path=db_path)['completed_at'] is None


def test_delete_task(db_path):
    task_id=add(db_path)
    delete_task(task_id,path=db_path)
    assert list_tasks(path=db_path)==[]

@pytest.mark.parametrize('title',['','   ','X'*151])
def test_bad_title_rejected(db_path,title):
    with pytest.raises(ValueError,match='title'):
        add(db_path,title=title)

@pytest.mark.parametrize('field,value', [('estimated_minutes',0),('estimated_minutes',1500),
                                        ('importance',6),('difficulty',0),('importance',True)])
def test_invalid_number_rejected(db_path,field,value):
    with pytest.raises(ValueError):
        add(db_path,**{field:value})


def test_sql_injection_is_data_not_sql(db_path):
    add(db_path,title="x'); DROP TABLE tasks; --")
    add(db_path,title='Other task')
    assert len(list_tasks(path=db_path))==2


def test_search_and_status_filter(db_path):
    add(db_path,title='Math quiz',status='Completed')
    add(db_path,title='Code project')
    assert len(list_tasks(status='Completed',path=db_path))==1
    assert len(list_tasks(search='code',path=db_path))==1


def test_deadline_metrics_ignore_completed(db_path):
    add(db_path,deadline=datetime(2026,10,1,9))
    add(db_path,title='Upcoming',deadline=datetime(2026,10,27,12))
    add(db_path,title='Done',deadline=datetime(2026,10,1,9),status='Completed')
    metrics=calculate_metrics(list_tasks(path=db_path),now=datetime(2026,10,25,9))
    assert metrics=={'total':3,'active':2,'completed':1,'overdue':1,'due_next_7_days':1}


def test_missing_task_raises(db_path):
    with pytest.raises(LookupError):
        set_task_status(999,'Completed',path=db_path)
    with pytest.raises(LookupError):
        delete_task(999,path=db_path)
