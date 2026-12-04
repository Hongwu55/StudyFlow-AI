"""Runs the Chapter 4 verification catalogue (evaluation/verification.py) inside pytest.

Timing-based and UI-driven rows are excluded here (they depend on the machine and are
covered by tests/test_app_ui.py and evaluation/benchmark.py); NFT02 needs real participants.
"""
from __future__ import annotations

import pytest

from evaluation.common import temp_db
from evaluation.verification import CATALOGUE, nft02_verdict

MACHINE_DEPENDENT = {'IT14', 'NFT01', 'NFT02', 'NFT03', 'NFT04', 'NFT05', 'NFT06', 'NFT07', 'NFT16'}
CASES = [c for c in CATALOGUE if c['id'] not in MACHINE_DEPENDENT]


@pytest.mark.parametrize('item', CASES, ids=[c['id'] for c in CASES])
def test_catalogue_case(item):
    with temp_db() as db:
        actual, passed = item['fn'](db)
    assert passed, f"{item['id']} {item['name']}: {actual}"


def test_catalogue_ids_are_unique_and_complete():
    ids = [c['id'] for c in CATALOGUE]
    assert len(ids) == len(set(ids))
    assert sum(i.startswith('FT') for i in ids) >= 25
    assert sum(i.startswith('IT') for i in ids) >= 12
    assert sum(i.startswith('NFT') for i in ids) >= 15


@pytest.mark.parametrize('sus,success,expected', [
    (72.5, 87.5, True),     # both targets met
    (72.5, 75.0, False),    # usable but task success below 80%
    (60.0, 100.0, False),   # SUS below the average of 68
    (80.0, None, False),    # task success not recorded: target cannot be confirmed
])
def test_nft02_requires_both_usability_targets(sus, success, expected):
    # aggregate summaries only (no participant data); mirrors analyze_sus_responses() keys
    text, passed = nft02_verdict({'participants': 12, 'sus_mean': sus, 'task_success_mean_pct': success})
    assert passed is expected
    assert f'mean SUS {sus}' in text
