from datetime import datetime,time
import pytest
from src.event_service import create_event,list_events,delete_event
from src.preference_service import get_preferences,set_preferences


def test_fixed_event_persists(db_path):
    event_id=create_event(title='AI lecture',event_type='Class',start_at=datetime(2026,11,2,9),
                          end_at=datetime(2026,11,2,11),path=db_path)
    assert list_events(path=db_path)[0]['id']==event_id
    delete_event(event_id,path=db_path)
    assert list_events(path=db_path)==[]


def test_overlapping_event_rejected(db_path):
    create_event(title='First',event_type='Class',start_at=datetime(2026,11,2,9),
                 end_at=datetime(2026,11,2,11),path=db_path)
    with pytest.raises(ValueError,match='overlap'):
        create_event(title='Second',event_type='Other',start_at=datetime(2026,11,2,10),
                     end_at=datetime(2026,11,2,12),path=db_path)


def test_adjacent_events_are_allowed(db_path):
    create_event(title='First',event_type='Class',start_at=datetime(2026,11,2,9),
                 end_at=datetime(2026,11,2,11),path=db_path)
    create_event(title='Second',event_type='Other',start_at=datetime(2026,11,2,11),
                 end_at=datetime(2026,11,2,12),path=db_path)
    assert len(list_events(path=db_path))==2


def test_invalid_event_times(db_path):
    with pytest.raises(ValueError):
        create_event(title='Bad',event_type='Class',start_at=datetime(2026,11,2,11),
                     end_at=datetime(2026,11,2,10),path=db_path)


def test_preferences_persist(db_path):
    assert get_preferences(path=db_path)['study_start']=='08:00'
    set_preferences(study_start=time(10),study_end=time(20),break_minutes=25,path=db_path)
    prefs=get_preferences(path=db_path)
    assert (prefs['study_start'],prefs['study_end'],prefs['break_minutes'])==('10:00','20:00',25)


def test_invalid_preferences(db_path):
    with pytest.raises(ValueError):
        set_preferences(study_start=time(20),study_end=time(9),break_minutes=15,path=db_path)
