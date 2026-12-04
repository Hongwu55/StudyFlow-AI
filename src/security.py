"""Optional local access control (NFR3) for shared computers.

When the environment variable STUDYFLOW_PASSCODE is set before launching Streamlit,
the interface stays locked until the passcode is entered. Comparison is constant-time
and repeated failures trigger a short lockout. The passcode is never stored in SQLite.
This is a lightweight safeguard for a single-user local prototype, not a substitute
for full multi-user authentication (listed as future work).
"""
from __future__ import annotations

import hmac
import os
from typing import Mapping, MutableMapping

MAX_ATTEMPTS = 5
LOCKOUT_SECONDS = 60


def configured_passcode(env: Mapping | None = None) -> str:
    env = os.environ if env is None else env
    return str(env.get('STUDYFLOW_PASSCODE', '') or '')


def verify_passcode(candidate: str, expected: str) -> bool:
    if not expected:
        return True
    if not isinstance(candidate, str):
        return False
    return hmac.compare_digest(candidate.encode('utf-8'), expected.encode('utf-8'))


def lockout_remaining(state: Mapping, now_ts: float) -> float:
    until = float(state.get('locked_until', 0.0) or 0.0)
    return max(0.0, until - now_ts)


def attempt_unlock(state: MutableMapping, candidate: str, expected: str, now_ts: float) -> tuple[bool, str]:
    """Update ``state`` (e.g. st.session_state) and return (unlocked, message)."""
    if lockout_remaining(state, now_ts) > 0:
        return False, f'Too many attempts. Try again in {int(lockout_remaining(state, now_ts)) + 1} s.'
    if verify_passcode(candidate, expected):
        state['unlocked'] = True
        state['failed_attempts'] = 0
        return True, 'Unlocked.'
    failures = int(state.get('failed_attempts', 0)) + 1
    state['failed_attempts'] = failures
    if failures >= MAX_ATTEMPTS:
        state['failed_attempts'] = 0
        state['locked_until'] = now_ts + LOCKOUT_SECONDS
        return False, f'Too many attempts. Locked for {LOCKOUT_SECONDS} seconds.'
    return False, f'Incorrect passcode ({MAX_ATTEMPTS - failures} attempt(s) left).'
