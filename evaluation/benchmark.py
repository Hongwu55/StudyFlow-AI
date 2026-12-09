"""Performance benchmark with varying task/schedule volumes (evaluation plan, 'System performance').

Measures priority-calculation time, schedule-generation time, database query time,
chatbot (offline) response time, reminder synchronisation time and the integrity
audit time for 10–1,000 synthetic tasks, plus the Streamlit page-render time.
Timings depend on the computer; the environment is recorded with the results.
Run:  python -m evaluation.benchmark
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import timedelta
from pathlib import Path
from random import Random
from time import perf_counter

from evaluation.common import EVIDENCE_DIR, NOW, at, environment, markdown_table, temp_db, timed
from src.chatbot_service import answer_question
from src.evaluation_service import read_only_audit
from src.event_service import create_event, list_events
from src.preference_service import get_preferences
from src.priority_service import rank_tasks
from src.reminder_service import sync_reminders
from src.scheduling_service import generate_schedule, list_study_blocks, save_study_blocks
from src.task_service import create_task, list_tasks

SIZES = (10, 30, 60, 120, 500, 1000)
ROOT = Path(__file__).resolve().parents[1]


def populate(db, n_tasks: int, seed: int = 3) -> None:
    rng = Random(seed)
    for i in range(n_tasks):
        create_task(title=f'Synthetic task {i}', category=rng.choice(['Assignment', 'Exam', 'Project', 'Study']),
                    deadline=NOW + timedelta(minutes=15 * rng.randint(8, 1300)),
                    estimated_minutes=rng.choice([30, 45, 60, 90, 120, 180]), importance=rng.randint(1, 5),
                    difficulty=rng.randint(1, 5), now=NOW, path=db)
    for day in range(7):  # a realistic week of classes
        for hour in (9, 14):
            create_event(title='Class', event_type='Class', start_at=at(day, hour), end_at=at(day, hour + 2), path=db)


def measure(n_tasks: int) -> dict:
    with temp_db() as db:
        populate(db, n_tasks)
        tasks, events, prefs = list_tasks(path=db), list_events(path=db), get_preferences(path=db)
        repeats = 3 if n_tasks >= 500 else 7
        rank = timed(lambda: rank_tasks(tasks, now=NOW), repeats=repeats)
        plan = timed(lambda: generate_schedule(tasks=tasks, events=events, preferences=prefs, existing_blocks=[],
                                               now=NOW, days=7, strategy='auto'), repeats=repeats)
        blocks = plan['result']['blocks']
        save_study_blocks(blocks, now=NOW, path=db, proposed_count=len(blocks))
        query = timed(lambda: list_tasks(path=db), repeats=repeats)
        blocks_query = timed(lambda: list_study_blocks(path=db), repeats=repeats)
        chat = timed(lambda: answer_question('What should I prioritise first?', now=NOW, path=db, log=False),
                     repeats=repeats)
        chat_plan = timed(lambda: answer_question('Suggest a study plan for this week', now=NOW, path=db, log=False),
                          repeats=repeats)
        first_sync = perf_counter()
        sync_reminders(now=NOW, path=db)
        sync_ms = (perf_counter() - first_sync) * 1000
        audit = timed(lambda: read_only_audit(now=NOW, path=db), repeats=3)
        return {'tasks': n_tasks, 'fixed_events': len(events), 'blocks_planned': len(blocks),
                'allocation_pct': plan['result']['allocation_percent'],
                'priority_ms_median': rank['median_ms'], 'priority_ms_p95': rank['p95_ms'],
                'schedule_ms_median': plan['median_ms'], 'schedule_ms_p95': plan['p95_ms'],
                'db_list_tasks_ms_median': query['median_ms'], 'db_list_sessions_ms_median': blocks_query['median_ms'],
                'chat_priority_ms_median': chat['median_ms'], 'chat_plan_ms_median': chat_plan['median_ms'],
                'reminder_sync_ms': round(sync_ms, 2),
                'audit_ms_median': audit['median_ms'], 'audit_checks_passed': audit['result']['summary']['checks_passed']}


def ui_render_times(n_tasks: int = 60) -> dict:
    """Render every page with Streamlit AppTest against a populated temporary database."""
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        return {'note': 'Streamlit not installed; UI timing skipped.'}
    old = os.environ.get('STUDYFLOW_DB')
    with tempfile.TemporaryDirectory(prefix='studyflow_ui_bench_', ignore_cleanup_errors=True) as folder:
        db = Path(folder) / 'ui.sqlite3'
        os.environ['STUDYFLOW_DB'] = str(db)
        try:
            from seed_demo import seed
            seed(path=db)
            t0 = perf_counter()
            app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120)
            app.run()
            first = (perf_counter() - t0) * 1000
            rows = []
            from evaluation.ui_pages import SECTIONS, open_section
            for page in SECTIONS:
                samples = []
                for _ in range(3):
                    t1 = perf_counter()
                    open_section(app, page)
                    samples.append((perf_counter() - t1) * 1000)
                samples.sort()
                rows.append({'page': page.split(' ', 1)[1], 'median_ms': round(samples[1], 1),
                             'max_ms': round(samples[-1], 1), 'errors': len(app.exception)})
            return {'first_script_run_ms': round(first, 1), 'pages': rows,
                    'note': 'Server-side script execution time per page (AppTest, demo data); '
                            'browser rendering time is excluded.'}
        finally:
            if old is None:
                os.environ.pop('STUDYFLOW_DB', None)
            else:
                os.environ['STUDYFLOW_DB'] = old


def run(sizes=SIZES, include_ui: bool = True) -> dict:
    rows = [measure(n) for n in sizes]
    result = {'environment': environment(), 'reference_time_myt': NOW.isoformat(timespec='minutes'), 'scaling': rows}
    if include_ui:
        result['ui'] = ui_render_times()
    return result


def write_evidence(result: dict) -> str:
    """Write performance_benchmark.json and .md to the evidence folder; return the Markdown text."""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / 'performance_benchmark.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    columns = ['tasks', 'blocks_planned', 'allocation_pct', 'priority_ms_median', 'schedule_ms_median',
               'db_list_tasks_ms_median', 'chat_priority_ms_median', 'chat_plan_ms_median', 'reminder_sync_ms',
               'audit_ms_median']
    md = ['# Performance benchmark', '', 'Environment: ' + ', '.join(f'{k} {v}' for k, v in result['environment'].items()),
          '', markdown_table(result['scaling'], columns)]
    if 'pages' in result.get('ui', {}):
        md += ['', f"UI: first script run {result['ui']['first_script_run_ms']} ms (cold, includes imports).", '',
               markdown_table(result['ui']['pages'], ['page', 'median_ms', 'max_ms', 'errors'])]
    text = '\n'.join(md) + '\n'
    (EVIDENCE_DIR / 'performance_benchmark.md').write_text(text, encoding='utf-8')
    return text


def main() -> None:
    print(write_evidence(run()))


if __name__ == '__main__':
    main()
