"""Public test deployment of StudyFlow AI (for example on Streamlit Community Cloud).

Switched on with the environment variable or Streamlit secret ``STUDYFLOW_PUBLIC_DEMO=1``.
The normal app is a single-user local prototype with one SQLite file. On a shared public
server that would let every visitor see and change everyone else's tasks, so public mode:

* gives each visitor a private, temporary SQLite database, chosen by a random 128-bit token
  that is kept only in the visitor's own browser (``localStorage``), so refreshing the page keeps the data
  and a shared or copied link never opens another visitor's database (version 1.15.1, see ``choose_database``);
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

from src import browser_backup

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


def choose_database(answer: object, base: Path) -> tuple[str | None, str]:
    """Pick this visitor's private database from what their browser sent (version 1.15.1).

    Until version 1.15 the token was also in the page address (``?s=<token>``). Anyone who received a copied link
    therefore opened the same database, so a student who shared the address shared their data. The token is now
    kept only in the visitor's own browser, and a token in the page address is ignored.

    ``answer`` is the browser's reply: ``{"token": ..., "payload": <browser copy>}``, with ``"legacy": true`` when the
    copy was saved by version 1.15 or earlier. Returns ``(token, how)``:

    * ``kept`` -- the server still has the database of this browser's token;
    * ``restored`` -- the server lost it (restart) and the browser's checked copy was restored;
    * ``moved`` -- a copy from version 1.15 or earlier: its token may have been shared through a link, so the copy
      is moved to a new token that only this browser knows, and the old shared database is never opened;
    * ``new`` -- nothing usable (``token`` is None): the caller creates a new database.
    """
    if not isinstance(answer, dict) or not valid_token(answer.get('token')):
        return None, 'new'
    token, payload, base = answer['token'], answer.get('payload'), Path(base)
    base.mkdir(parents=True, exist_ok=True)
    if answer.get('legacy'):
        fresh = new_token()
        if browser_backup.restore(payload, token, session_db(fresh, base)):
            return fresh, 'moved'
        return None, 'new'
    path = session_db(token, base)
    if path.exists():
        return token, 'kept'
    if browser_backup.restore(payload, token, path):
        return token, 'restored'
    return None, 'new'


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
