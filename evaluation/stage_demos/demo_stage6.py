"""Reproducible Stage 6 end-to-end demo in an isolated TEMPORARY database.

Produces synthetic integration evidence. It does NOT evaluate actual students.
python -m evaluation.stage_demos.demo_stage6
"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime,timedelta,time
from pathlib import Path
from time import perf_counter

from src.storage import init_db
from src.task_service import create_task,list_tasks,get_task,set_task_status
from src.event_service import create_event,list_events
from src.preference_service import get_preferences,set_preferences
from src.priority_service import rank_tasks
from src.scheduling_service import generate_schedule,save_study_blocks,list_study_blocks
from src.reminder_service import sync_reminders,list_reminders
from src.chatbot_service import answer_question,confirm_status_action,student_snapshot
from src.evaluation_service import read_only_audit

NOW=datetime(2026,12,1,8,0)


def run_demo() -> dict:
    with tempfile.TemporaryDirectory(prefix='studyflow_stage6_') as temporary:
        db=Path(temporary)/'scenario.sqlite3'
        init_db(db)
        set_preferences(study_start=time(8),study_end=time(19),break_minutes=15,path=db)
        tid=create_task(title='Stage 6 synthetic report',category='Assignment',
                        deadline=NOW+timedelta(days=2),estimated_minutes=120,
                        importance=5,difficulty=4,path=db)
        create_task(title='Synthetic reading',category='Study',
                    deadline=NOW+timedelta(days=5),estimated_minutes=45,
                    importance=2,difficulty=2,path=db)
        create_event(title='Example lecture',event_type='Class',
                     start_at=NOW+timedelta(hours=1),end_at=NOW+timedelta(hours=3),path=db)
        times={}
        t0=perf_counter()
        priorities=rank_tasks(list_tasks(path=db),now=NOW)
        times['priority_ms']=round((perf_counter()-t0)*1000,3)
        t0=perf_counter()
        plan=generate_schedule(tasks=list_tasks(path=db),events=list_events(path=db),
                               preferences=get_preferences(path=db),existing_blocks=[],
                               now=NOW,days=7,max_block_minutes=60)
        times['schedule_ms']=round((perf_counter()-t0)*1000,3)
        accepted=save_study_blocks(plan['blocks'],now=NOW,path=db)
        t0=perf_counter()
        reminders=sync_reminders(now=NOW,path=db)
        times['reminder_sync_ms']=round((perf_counter()-t0)*1000,3)
        t0=perf_counter()
        answer=answer_question('What should I prioritize first?',now=NOW,path=db)
        times['offline_chat_ms']=round((perf_counter()-t0)*1000,3)
        proposed=answer_question(f'Mark task #{tid} complete',now=NOW,path=db)
        assert proposed['mode']=='confirmation' and get_task(tid,path=db)['status']!='Completed'
        audit_before=read_only_audit(now=NOW,path=db)
        confirm_status_action(proposed['proposal'],now=NOW,path=db)
        sync_reminders(now=NOW,path=db)
        audit_after=read_only_audit(now=NOW,path=db)
        assert get_task(tid,path=db)['status']=='Completed'
        assert all(x['status']=='PASS' for x in audit_after['checks']),audit_after['issues']
        return {
            'evidence_type':'SYNTHETIC SELF-TEST — NOT USER-STUDY RESULTS',
            'scenario':'Task -> priority -> schedule -> save -> reminder -> chatbot -> confirmed completion -> audit',
            'created_task_count':2,
            'priority_order':[x['title'] for x in priorities if x['status']!='Completed'],
            'planned_study_blocks':len(plan['blocks']),
            'study_minutes_requested':plan['requested_minutes'],
            'study_minutes_allocated':plan['allocated_minutes'],
            'accepted_blocks':accepted,
            'reminders_created':reminders['created'],
            'offline_chat_mode':answer['mode'],
            'action_was_pending_before_confirmation':proposed['mode']=='confirmation',
            'completed_only_after_confirmation':True,
            'checks_passed_before':audit_before['summary']['checks_passed'],
            'checks_passed_after':audit_after['summary']['checks_passed'],
            'checks_total':audit_after['summary']['checks_total'],
            'timings_observed_ms':times,
            'caveat':'Performance is local to this environment. No Streamlit UI or paid LLM call was tested.'
        }


if __name__=='__main__':
    print(json.dumps(run_demo(),indent=2,ensure_ascii=False))
