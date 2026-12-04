"""Shared helpers for the reproducible evaluation scripts.

Every evaluation runs against a NEW temporary SQLite database filled with synthetic,
fictional records (CP1 section 3.5.2). The student's real database is never opened.
"""
from __future__ import annotations

import platform
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from typing import Callable, Mapping, Sequence

from src.storage import init_db

# Monday 7 December 2026, 08:00 MYT — fixed so that results are identical on every run.
NOW = datetime(2026, 12, 7, 8, 0)
EVIDENCE_DIR = Path(__file__).resolve().parents[1] / 'docs' / 'evidence'


@contextmanager
def temp_db(prefix: str = 'studyflow_eval_'):
    with tempfile.TemporaryDirectory(prefix=prefix, ignore_cleanup_errors=True) as folder:
        db = Path(folder) / 'evaluation.sqlite3'
        init_db(db)
        yield db


def at(days: int = 0, hour: int = 8, minute: int = 0, base: datetime = NOW) -> datetime:
    return datetime.combine((base + timedelta(days=days)).date(), time(hour, minute))


def timed(fn: Callable, repeats: int = 7) -> dict:
    """Run ``fn`` several times and report timing statistics in milliseconds."""
    samples = []
    result = None
    for _ in range(repeats):
        t0 = perf_counter()
        result = fn()
        samples.append((perf_counter() - t0) * 1000)
    ordered = sorted(samples)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
    return {'result': result, 'mean_ms': round(mean(samples), 3), 'median_ms': round(median(samples), 3),
            'p95_ms': round(p95, 3), 'max_ms': round(max(samples), 3), 'runs': repeats}


def schedule_violations(blocks: Sequence[Mapping], *, tasks: Sequence[Mapping], events: Sequence[Mapping],
                        preferences: Mapping, existing: Sequence[Mapping] = ()) -> list[str]:
    """Independent checker (does not reuse the scheduler's own validation code).

    Returns a list of human-readable violations of the hard constraints:
    study window, same-day blocks, deadline, fixed events, overlap/break buffer
    between blocks, and total planned time not exceeding the estimate.
    """
    issues: list[str] = []
    start_clock = time.fromisoformat(preferences['study_start'])
    end_clock = time.fromisoformat(preferences['study_end'])
    gap = timedelta(minutes=int(preferences['break_minutes']))
    by_id = {int(t['id']): t for t in tasks}
    parsed = [(int(b['task_id']), datetime.fromisoformat(b['start_at']), datetime.fromisoformat(b['end_at']))
              for b in blocks]
    planned: dict[int, int] = {}
    for tid, a, b in parsed:
        task = by_id[tid]
        if not (a.date() == b.date() and start_clock <= a.time() and b.time() <= end_clock):
            issues.append(f'task {tid}: block {a:%d %H:%M} outside study window')
        if b > datetime.fromisoformat(task['deadline']):
            issues.append(f'task {tid}: block ends after deadline')
        for e in events:
            if a < datetime.fromisoformat(e['end_at']) and b > datetime.fromisoformat(e['start_at']):
                issues.append(f'task {tid}: block overlaps fixed event {e["title"]}')
        planned[tid] = planned.get(tid, 0) + int((b - a).total_seconds() // 60)
    everything = parsed + [(int(x['task_id']), datetime.fromisoformat(x['start_at']),
                            datetime.fromisoformat(x['end_at'])) for x in existing]
    for i, (_, a1, b1) in enumerate(everything):
        for _, a2, b2 in everything[i + 1:]:
            if a1 < b2 + gap and a2 < b1 + gap:
                issues.append(f'blocks {a1:%d %H:%M} and {a2:%d %H:%M} overlap or violate the break')
    for tid, minutes in planned.items():
        if minutes > int(by_id[tid]['estimated_minutes']):
            issues.append(f'task {tid}: planned {minutes} min exceeds estimate')
    return issues


def environment() -> dict:
    import sqlite3
    info = {'python': sys.version.split()[0], 'platform': platform.platform(),
            'processor': platform.processor() or platform.machine(), 'sqlite': sqlite3.sqlite_version}
    for name in ('streamlit', 'pandas', 'altair', 'pytest'):
        try:
            module = __import__(name)
            info[name] = getattr(module, '__version__', 'installed')
        except ImportError:
            info[name] = 'not installed'
    return info


def markdown_table(rows: Sequence[Mapping], columns: Sequence[str]) -> str:
    def cell(value) -> str:
        return str(value).replace('|', '\\|').replace('\n', ' ')
    lines = ['| ' + ' | '.join(columns) + ' |', '|' + '|'.join('---' for _ in columns) + '|']
    lines += ['| ' + ' | '.join(cell(r.get(c, '')) for c in columns) + ' |' for r in rows]
    return '\n'.join(lines)
