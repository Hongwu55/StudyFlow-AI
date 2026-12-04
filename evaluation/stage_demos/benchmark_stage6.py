"""Synthetic CPU benchmark, not a performance guarantee or student study."""
from __future__ import annotations
import json
from datetime import datetime,timedelta
from statistics import mean
from time import perf_counter
from src.priority_service import rank_tasks
from src.scheduling_service import generate_schedule

NOW=datetime(2026,12,1,8,0)
PREF={'study_start':'08:00','study_end':'22:00','break_minutes':15}


def tasks_for(n):
    return [{'id':i+1,'title':f'Synthetic task {i+1}','description':'',
             'category':'Assignment','status':'Not started',
             'deadline':(NOW+timedelta(days=2+i%8,hours=i%6)).isoformat(timespec='minutes'),
             'estimated_minutes':45+(i%4)*15,'importance':1+i%5,
             'difficulty':1+(i*3)%5} for i in range(n)]


def run(repetitions=4):
    data=[]
    for size in (10,30,60):
        tasks=tasks_for(size)
        times1=[];times2=[];allocated=[]
        for _ in range(repetitions):
            start=perf_counter();rank_tasks(tasks,now=NOW);times1.append((perf_counter()-start)*1000)
            start=perf_counter();result=generate_schedule(tasks=tasks,events=[],preferences=PREF,
                  existing_blocks=[],now=NOW,days=7,max_block_minutes=90)
            times2.append((perf_counter()-start)*1000)
            allocated.append(result['allocation_percent'])
        data.append({'synthetic_tasks':size,'priority_avg_ms':round(mean(times1),3),
                     'schedule_avg_ms':round(mean(times2),3),
                     'allocation_percent_in_this_scenario':round(mean(allocated),1),
                     'iterations':repetitions})
    return {'kind':'SYNTHETIC LOCAL BENCHMARK - NOT END USER RESULTS',
            'conditions':'No events; 08:00–22:00, 15-minute breaks, seven-day planning horizon',
            'results':data,'caution':'Hardware dependent; rerun on your target machine; no production load guarantee.'}

if __name__=='__main__':
    print(json.dumps(run(),indent=2))
