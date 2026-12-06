"""Copy of a public visitor's database kept in their own browser (version 1.4).

Streamlit Community Cloud keeps files only until the app restarts: a reboot, a new push or the app going to sleep
starts a fresh server, so every visitor database in the temporary folder is gone. The visitor's link then opened a
new database filled with the demo records again, so deleted records "came back" and new records were lost.

Now the app sends a compressed copy of the visitor's database to their browser after every change (browser
``localStorage``, on the visitor's own device). When the server has no database for the visitor, the app asks the
browser for that copy and restores it. Nothing is stored anywhere else.

The copy comes back from the browser, so it is checked like any outside input before it is used: size limits, the
SQLite file header, ``PRAGMA integrity_check``, and only the tables and indexes StudyFlow creates (no views or
triggers). A copy that fails a check is ignored and the visitor starts with the demo records.

This module has no Streamlit dependency so it can be unit-tested; ``app.py`` does the glue.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import os
import sqlite3
import zlib
from datetime import datetime, timezone
from pathlib import Path

FORMAT = 1
MAX_DATABASE_BYTES = 20 * 1024 * 1024      # a visitor database is about 0.1 MB
MAX_ENCODED_CHARS = 8 * 1024 * 1024        # browsers keep about 5 MB per site
SQLITE_HEADER = b'SQLite format 3\x00'
REQUIRED_TABLES = {'tasks', 'fixed_events', 'study_blocks', 'reminders'}


def fingerprint(path: Path) -> str | None:
    """Cheap change check: a hash of the database file, or None when there is no file."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def snapshot(path: Path, token: str) -> dict:
    """A consistent, compressed copy of the database, ready to be stored in the browser."""
    path = Path(path)
    temp = path.with_name(path.name + '.snapshot')
    try:
        source, target = sqlite3.connect(str(path)), sqlite3.connect(str(temp))
        try:
            source.backup(target)
        finally:
            source.close()
            target.close()
        raw = temp.read_bytes()
    finally:
        temp.unlink(missing_ok=True)
    return {'format': FORMAT, 'token': token, 'saved_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'database': base64.b64encode(gzip.compress(raw, mtime=0)).decode('ascii')}


def _decode(payload: object) -> bytes | None:
    if not isinstance(payload, dict) or payload.get('format') != FORMAT:
        return None
    encoded = payload.get('database')
    if not isinstance(encoded, str) or not encoded or len(encoded) > MAX_ENCODED_CHARS:
        return None
    try:
        packed = base64.b64decode(encoded, validate=True)
        inflater = zlib.decompressobj(wbits=31)                 # gzip, with a size limit (no "zip bomb")
        raw = inflater.decompress(packed, MAX_DATABASE_BYTES + 1)
    except (ValueError, zlib.error):
        return None
    if len(raw) > MAX_DATABASE_BYTES or inflater.unconsumed_tail or not raw.startswith(SQLITE_HEADER):
        return None
    return raw


def _looks_like_studyflow(path: Path) -> bool:
    try:
        conn = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)
        try:
            conn.execute('PRAGMA trusted_schema = OFF')
            if conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                return False
            objects = conn.execute('SELECT type, name FROM sqlite_master').fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return False
    if any(kind not in ('table', 'index') for kind, _ in objects):
        return False                                             # StudyFlow never creates views or triggers
    return REQUIRED_TABLES <= {name for kind, name in objects if kind == 'table'}


def restore(payload: object, token: str, target: Path) -> bool:
    """Write the browser copy to ``target`` if it is a valid StudyFlow database of this visitor."""
    if not isinstance(payload, dict) or payload.get('token') != token:
        return False
    raw = _decode(payload)
    if raw is None:
        return False
    target = Path(target)
    temp = target.with_name(target.name + '.restore')
    try:
        temp.write_bytes(raw)
        if not _looks_like_studyflow(temp):
            return False
        os.replace(temp, target)
        return True
    except OSError:
        return False
    finally:
        temp.unlink(missing_ok=True)
