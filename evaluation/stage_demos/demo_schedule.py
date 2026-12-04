"""Reproducible synthetic Stage 3 scheduling demo; never touches a real student database."""
from datetime import datetime, timedelta
from src.scheduling_service import generate_schedule

now = datetime(2026, 12, 1, 8, 0)

def new_task(n, name, deadline_days, minutes, importance, difficulty):
    return {'id':n, 'title':name, 'status':'Not started',
        'deadline':(now+timedelta(days=deadline_days)).isoformat(timespec='minutes'),
        'estimated_minutes':minutes,'importance':importance,'difficulty':difficulty}

tasks=[
    new_task(1,'Capstone milestone',2,180,5,4),
    new_task(2,'Mathematics quiz revision',3,90,4,2),
    new_task(3,'Reading assignment',6,60,2,2),
]
fixed=[{'start_at':datetime(2026,12,1,9).isoformat(timespec='minutes'),
        'end_at':datetime(2026,12,1,11).isoformat(timespec='minutes'),
        'title':'Fixed lecture'}]
prefs={'study_start':'08:00','study_end':'18:00','break_minutes':15}
result=generate_schedule(tasks=tasks,events=fixed,preferences=prefs,
    existing_blocks=[],now=now,days=7,max_block_minutes=90)
print('Stage 3 synthetic demonstration (not real user data)')
print('Study window: 08:00–18:00, 15-min breaks; fixed lecture 09:00–11:00')
for b in result['blocks']:
    print(f"{b['start_at'].replace('T',' ')} -> {b['end_at'].replace('T',' ')} | "
          f"{b['task_title']} ({b['priority_level']}: {b['priority_score']}, {b['duration_minutes']} min)")
print(f"Allocated: {result['allocated_minutes']} / {result['requested_minutes']} minutes "
      f"({result['allocation_percent']}%).")
if result['unscheduled']:
    print('Outstanding:',result['unscheduled'])
