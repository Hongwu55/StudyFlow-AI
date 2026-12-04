"""CPU-only local context and offline-response timing (not live API latency)."""
import statistics
import tempfile
from datetime import datetime,timedelta
from pathlib import Path
from time import perf_counter
from src.storage import init_db
from src.task_service import create_task
from src.chatbot_service import student_snapshot,offline_answer

NOW=datetime(2026,11,24,10,0)
with tempfile.TemporaryDirectory() as folder:
    path=Path(folder)/'benchmark.sqlite3'
    init_db(path)
    for i in range(50):
        create_task(title=f'Benchmark task {i+1}',deadline=NOW+timedelta(hours=i+12),
                    estimated_minutes=60,importance=i%5+1,difficulty=3,path=path)
    durations=[]
    for _ in range(30):
        start=perf_counter()
        snapshot=student_snapshot(now=NOW,path=path)
        offline_answer('What should I prioritize first?',snapshot)
        durations.append((perf_counter()-start)*1000)
    print('Stage 5 local benchmark: 50 synthetic tasks, 30 runs')
    print(f'Mean local context + preview: {statistics.mean(durations):.2f} ms')
    print(f'Median: {statistics.median(durations):.2f} ms; max: {max(durations):.2f} ms')
    print('NOT a measure of remote LLM latency, model accuracy, or user satisfaction.')
