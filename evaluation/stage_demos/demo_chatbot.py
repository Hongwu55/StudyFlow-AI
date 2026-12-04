"""Repeatable offline Stage 5 chatbot demonstration; no API key/network required."""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from src.storage import init_db
from src.task_service import create_task, get_task
from src.event_service import create_event
from src.chatbot_service import answer_question, confirm_status_action

NOW = datetime(2026, 11, 24, 10, 0)


def main():
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'demo.sqlite3'
        init_db(path)
        task_id=create_task(title='Finish capstone report',deadline=NOW+timedelta(days=1),
            description='Only stored locally, not sent in LLM snapshot.',
            estimated_minutes=180,importance=5,difficulty=4,path=path)
        create_task(title='Review lecture slides',deadline=NOW+timedelta(days=6),
            estimated_minutes=45,importance=2,difficulty=2,path=path)
        create_event(title='Scheduled lecture',event_type='Class',
            start_at=NOW+timedelta(hours=3),end_at=NOW+timedelta(hours=5),path=path)
        print('STAGE 5 SYNTHETIC DEMO — reference time: 24 Nov 2026 10:00 MYT')
        for question in ['What is due this week?', 'What should I prioritize?', 'Show my study preferences']:
            output=answer_question(question,now=NOW,path=path)
            print('\nSTUDENT:',question)
            print('ASSISTANT (OFFLINE, NOT LLM):',output['text'])
        question=f'Mark task #{task_id} complete'
        proposal=answer_question(question,now=NOW,path=path)
        print('\nSTUDENT:',question)
        print('ASSISTANT:',proposal['text'])
        print('BEFORE CONFIRMATION:',get_task(task_id,path=path)['status'])
        outcome=confirm_status_action(proposal['proposal'],now=NOW,path=path)
        print('STUDENT CLICKS CONFIRM:',outcome)
        print('AFTER CONFIRMATION:',get_task(task_id,path=path)['status'])
        print('\nNOTE: Live LLM mode requires your own API key, consent, and connectivity.')


if __name__=='__main__':
    main()
