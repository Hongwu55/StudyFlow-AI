"""Public test deployment of StudyFlow AI (for example on Streamlit Community Cloud).

Switched on with the environment variable or Streamlit secret ``STUDYFLOW_PUBLIC_DEMO=1``.
The normal app is a single-user local prototype with one SQLite file. On a shared public
server that would let every visitor see and change everyone else's tasks, so public mode:

* gives each visitor a private, temporary SQLite database, chosen by a random 128-bit token
  that is kept in the page address (``?s=<token>``), so refreshing the page keeps the data;
* fills each new database with the fictional demo records used by the evaluation tasks;
* deletes databases that have not been used for ``RETENTION_HOURS``;
* turns off the live LLM mode, so visitors are never asked for an API key.

This module has no Streamlit dependency so it can be unit-tested; ``app.py`` does the glue.
"""
from __future__ import annotations

import os
import re
import secrets
import tempfile
import time
from pathlib import Path
from typing import Mapping

RETENTION_HOURS = 24
_TOKEN = re.compile(r'[0-9a-f]{32}')
_TRUE = {'1', 'true', 'yes', 'on'}

# The scripted tasks of the user evaluation (docs/USER_EVALUATION_GUIDE.md, section 4).
EVALUATION_TASKS = (
    ('T1', 'Add the assignment "Marketing report", due next Friday 17:00, 3 hours, importance 4.'),
    ('T2', 'Change the deadline of "Marketing report" to next Monday 12:00.'),
    ('T3', 'Find which task the system recommends first, and why.'),
    ('T4', 'Add a fixed class tomorrow 10:00-12:00, then generate a study schedule and save the suggested blocks.'),
    ('T5', 'Open the weekly calendar and check what is planned for tomorrow.'),
    ('T6', 'Ask the chatbot what is due this week and compare the answer with the task list.'),
    ('T7', 'Using only the chatbot, add "Quiz revision due Thursday 8pm" and confirm it.'),
    ('T8', 'Find a reminder in the Reminder Centre, then snooze or dismiss it.'),
)


def _env(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def enabled(env: Mapping[str, str] | None = None) -> bool:
    return str(_env(env).get('STUDYFLOW_PUBLIC_DEMO', '')).strip().lower() in _TRUE


def sessions_dir(env: Mapping[str, str] | None = None) -> Path:
    raw = _env(env).get('STUDYFLOW_PUBLIC_DIR') or str(Path(tempfile.gettempdir()) / 'studyflow_public')
    return Path(raw).expanduser()


def feedback_url(env: Mapping[str, str] | None = None) -> str:
    """Link to the evaluation questionnaire; only https links are shown."""
    url = str(_env(env).get('STUDYFLOW_FEEDBACK_URL', '')).strip()
    return url if url.startswith('https://') and ' ' not in url else ''


def valid_token(token: object) -> bool:
    return isinstance(token, str) and _TOKEN.fullmatch(token) is not None


def new_token() -> str:
    return secrets.token_hex(16)


def session_db(token: str, base: Path) -> Path:
    """Database file of one visitor. The token is validated, so it can never point outside ``base``."""
    if not valid_token(token):
        raise ValueError('Invalid session token.')
    return Path(base) / f'{token}.sqlite3'


def purge_expired(base: Path, now: float | None = None, hours: float = RETENTION_HOURS) -> int:
    """Delete visitor databases (and SQLite side files) unused for ``hours``; return how many were removed."""
    base = Path(base)
    if not base.is_dir():
        return 0
    cutoff = (time.time() if now is None else now) - hours * 3600
    removed = 0
    for path in base.glob('*.sqlite3*'):
        if not valid_token(path.name.split('.', 1)[0]):
            continue
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += path.suffix == '.sqlite3'
        except OSError:  # another visitor's request may be using or removing it
            continue
    return removed


def touch(path: Path) -> None:
    """Mark a visitor database as used now, so it is kept for another ``RETENTION_HOURS``."""
    try:
        os.utime(path)
    except OSError:
        pass
