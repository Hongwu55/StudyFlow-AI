"""Optional synthetic-data benchmarking for Stage 2 priority ranking.

python -m evaluation.stage_demos.benchmark_priority
All results are generated on the current computer; no external data is accessed.
"""
from datetime import datetime, timedelta
from random import Random
from statistics import median
from time import perf_counter
from src.priority_service import rank_tasks


def make_tasks(n: int, seed: int = 1703):
    r = Random(seed)
    reference = datetime(2026, 11, 23, 10, 0)
    tasks = []
    for i in range(1, n + 1):
        tasks.append({
            'id': i, 'title': f'Test task {i}',
            'deadline': (reference + timedelta(hours=r.randint(-48, 720))).isoformat(timespec='minutes'),
            'estimated_minutes': r.randrange(15, 241, 15),
            'importance': r.randint(1, 5), 'difficulty': r.randint(1, 5),
            'status': 'Completed' if i % 13 == 0 else 'Not started',
        })
    return tasks, reference


if __name__ == '__main__':
    print('Stage 2 task ranking benchmark (median wall-clock; local synthetic data)')
    for count in (10, 100, 500):
        tasks, now = make_tasks(count)
        samples = []
        for _ in range(7):
            start = perf_counter()
            ranked = rank_tasks(tasks, now=now)
            samples.append((perf_counter() - start) * 1000)
        print(f'{count:>4} tasks : median {median(samples):8.2f} ms; {len(ranked)} records')
