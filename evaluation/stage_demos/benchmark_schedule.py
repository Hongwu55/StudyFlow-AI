"""Reproducible synthetic runtime test; results depend on machine hardware."""
from datetime import datetime, timedelta
from statistics import median
from time import perf_counter
from src.scheduling_service import generate_schedule

now=datetime(2026,12,1,8,0)
prefs={'study_start':'09:00','study_end':'18:00','break_minutes':15}
print('Synthetic scheduling benchmark (median of 3 runs; machine-dependent)')
for n in (10,25,50):
    tasks=[{'id':i+1,'title':f'Task {i+1}','status':'Not started',
            'deadline':(now+timedelta(days=2+i%5)).isoformat(timespec='minutes'),
            'estimated_minutes':60+(i%4)*30,'importance':1+i%5,'difficulty':1+i%5} for i in range(n)]
    times=[]
    for _ in range(3):
        start=perf_counter()
        result=generate_schedule(tasks=tasks,events=[],preferences=prefs,
                                 existing_blocks=[],now=now,days=7,max_block_minutes=90)
        times.append((perf_counter()-start)*1000)
    print(f'{n:3d} tasks: median {median(times):.1f} ms; '
          f"{result['allocation_percent']:.1f}% allocated")
