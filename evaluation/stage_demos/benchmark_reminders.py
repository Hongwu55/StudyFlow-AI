"""Optional repeatable CPU-only benchmark of the Stage 4 reminder refresh."""
from datetime import datetime,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from src.storage import init_db,db_connection,utc_stamp
from src.reminder_service import sync_reminders

NOW=datetime(2026,12,4,9,0)


def measure(count: int) -> tuple[float,float,int]:
    with TemporaryDirectory(prefix='cp2_reminder_bench_') as tmp:
        db=Path(tmp)/'bench.sqlite3'
        init_db(db)
        stamp=utc_stamp()
        with db_connection(db) as conn:
            conn.executemany('''INSERT INTO tasks
                (title,description,category,deadline,estimated_minutes,importance,difficulty,
                 status,created_at,updated_at,completed_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,NULL)''', [
                (f'Work item {i}','','Assignment',
                 (NOW+timedelta(days=(i%14)+1,hours=i%8)).isoformat(timespec='minutes'),
                 45+15*(i%6),1+(i%5),1+((i+2)%5),'Not started',stamp,stamp)
                 for i in range(count)])
        t0=perf_counter()
        first=sync_reminders(now=NOW,path=db)
        cold=perf_counter()-t0
        t1=perf_counter()
        second=sync_reminders(now=NOW,path=db)
        warm=perf_counter()-t1
        assert second['created']==0, 'A second sync must not duplicate reminders'
        return cold,warm,first['created']


if __name__=='__main__':
    print('Synthetic reminder refresh benchmark; timings depend on hardware.')
    print('Tasks | first sync seconds | repeat sync seconds | new reminders')
    for n in (25,100,250):
        cold,warm,count=measure(n)
        print(f'{n:>5} | {cold:>18.4f} | {warm:>19.4f} | {count:>13}')
