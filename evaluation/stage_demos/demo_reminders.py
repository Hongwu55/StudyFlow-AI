"""Deterministic Stage 4 demonstration. Uses a temporary DB, not the student's data."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from src.storage import init_db
from src.task_service import create_task
from src.scheduling_service import save_study_blocks
from src.reminder_service import (
    due_reminders, list_reminders, respond_to_reminder,
    set_reminder_settings, sync_reminders,
)

NOW = datetime(2026, 12, 4, 10, 0)


def run() -> None:
    with TemporaryDirectory(prefix='cp2_stage4_') as temp:
        db=Path(temp)/'demo.sqlite3'
        init_db(db)
        set_reminder_settings(enabled=True,quiet_start='00:00',quiet_end='00:00',
                              study_lead_minutes=15,path=db)
        urgent=create_task(path=db,title='Capstone submission',category='Assignment',
            deadline=NOW+timedelta(minutes=10),estimated_minutes=60,
            importance=5,difficulty=4)
        planned=create_task(path=db,title='Research reading',category='Study',
            deadline=NOW+timedelta(days=3),estimated_minutes=60,
            importance=3,difficulty=2)
        start=NOW+timedelta(hours=2)
        save_study_blocks([{'task_id':planned,'start_at':start,
                            'end_at':start+timedelta(minutes=60)}],now=NOW,path=db)
        print('STAGE 4 ADAPTIVE REMINDER DEMONSTRATION (synthetic, temporary data)')
        result=sync_reminders(now=NOW,path=db)
        print(f"Created reminders: {result['created']} | Cancelled: {result['cancelled']}")
        for rem in list_reminders(path=db):
            print(f"  #{rem['id']} {rem['kind']}: {rem['task_title']} | Scheduled {rem['scheduled_at']} "
                  f"| Target {rem['target_at']} | {rem['status']}")
        due=due_reminders(now=NOW,path=db)
        print(f'Due at reference time: {len(due)}')
        urgent_rem=next(r for r in due if r['task_id']==urgent)
        respond_to_reminder(urgent_rem['id'],action='Snooze',now=NOW,
                            snooze_minutes=5,path=db)
        print(f'After snooze: {len(due_reminders(now=NOW,path=db))} due immediately')
        later=NOW+timedelta(minutes=5)
        print(f'5 min later: {len(due_reminders(now=later,path=db))} due')
        respond_to_reminder(urgent_rem['id'],action='Acknowledge',now=later,path=db)
        print('Acknowledged urgent reminder; history is persisted.')
        sync_reminders(now=NOW+timedelta(hours=1,minutes=45),path=db)
        print('Study session reminder due at 11:45:')
        for rem in due_reminders(now=NOW+timedelta(hours=1,minutes=45),path=db):
            print(f"  {rem['kind']} | {rem['task_title']} | {rem['status']}")
        print('Temporary database removed at end; your real tasks are untouched.')


if __name__ == '__main__':
    run()
