"""Reproducible Stage 2 demonstration; no database or Streamlit required.

python -m evaluation.stage_demos.demo_priority
"""
from datetime import datetime, timedelta
from src.priority_service import rank_tasks

REFERENCE_TIME = datetime(2026, 11, 23, 10, 0)


def record(id, title, hours_due, importance, difficulty, duration, status='Not started'):
    return {
        'id': id, 'title': title,
        'deadline': (REFERENCE_TIME + timedelta(hours=hours_due)).isoformat(timespec='minutes'),
        'importance': importance, 'difficulty': difficulty,
        'estimated_minutes': duration, 'status': status,
    }


def example_rows():
    return [
        record(1, 'Major programming assignment', 36, 5, 4, 360),
        record(2, 'Revise for quiz', 60, 4, 3, 90),
        record(3, 'Non-urgent article reading', 12 * 24, 2, 2, 45),
        record(4, 'Complete capstone report', 42, 5, 5, 480),
        record(5, 'Already submitted work', -24, 5, 4, 120, 'Completed'),
    ]


if __name__ == '__main__':
    print('STAGE 2 / REPRODUCIBLE PRIORITIZATION DEMONSTRATION')
    print('Reference time:', REFERENCE_TIME.isoformat(timespec='minutes'), '(MYT)')
    print('-' * 88)
    for position, item in enumerate(rank_tasks(example_rows(), now=REFERENCE_TIME), start=1):
        score = '-' if item['priority_score'] is None else f"{item['priority_score']:.1f}"
        print(f"{position}. {item['title']:<32}  {item['priority_level']:<9}  {score:>5}/100")
        print('   Reason:', item['priority_reason'])
