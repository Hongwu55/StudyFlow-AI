"""Regenerate every piece of Chapter 4 evidence in one command.

    python -m evaluation.run_all            # full run (about 3–4 minutes)
    python -m evaluation.run_all --quick    # skip the UI timing and the 500/1,000-task sizes

Outputs (docs/evidence/): automated test report, AI feature evaluation, functional /
integration / non-functional test tables, performance benchmark and an index file.
Only synthetic data in temporary databases is used. User-study results are never generated.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from evaluation import ai_scenarios, benchmark, verification
from evaluation.common import EVIDENCE_DIR, environment, markdown_table

ROOT = Path(__file__).resolve().parents[1]


def run_pytest() -> dict:
    report = EVIDENCE_DIR / 'pytest_report.xml'
    completed = subprocess.run([sys.executable, '-m', 'pytest', '-q', f'--junitxml={report}'], cwd=ROOT,
                               capture_output=True, text=True)
    (EVIDENCE_DIR / 'pytest_output.txt').write_text(completed.stdout[-20000:] + completed.stderr[-5000:],
                                                     encoding='utf-8')
    suite = ET.parse(report).getroot()
    suite = suite if suite.tag == 'testsuite' else suite.find('testsuite')
    counts = {k: int(suite.get(k, 0)) for k in ('tests', 'failures', 'errors', 'skipped')}
    counts['passed'] = counts['tests'] - counts['failures'] - counts['errors'] - counts['skipped']
    counts['seconds'] = round(float(suite.get('time', 0)), 1)
    per_file: dict[str, int] = {}
    for case in suite.iter('testcase'):
        name = (case.get('classname') or '').split('.')[-1]
        per_file[name] = per_file.get(name, 0) + 1
    counts['by_file'] = per_file
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--quick', action='store_true')
    args = parser.parse_args()
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now()

    print('1/4 automated test suite (pytest)…')
    tests = run_pytest()
    print('   ', tests)

    print('2/4 AI feature evaluation…')
    ai_scenarios.main()

    print('3/4 functional, integration and non-functional verification…')
    rows = verification.run_catalogue()
    summary = verification.write_evidence(rows)
    print('   ', summary)

    print('4/4 performance benchmark…')
    sizes = (10, 30, 60, 120) if args.quick else benchmark.SIZES
    bench = benchmark.run(sizes=sizes, include_ui=not args.quick)
    benchmark.write_evidence(bench)

    ai = json.loads((EVIDENCE_DIR / 'ai_feature_evaluation.json').read_text(encoding='utf-8'))
    index = {
        'generated_at_local': started.isoformat(timespec='seconds'),
        'environment': environment(),
        'pytest': tests,
        'ai_feature_summary': ai['summary'],
        'verification_summary': summary,
        'benchmark_sizes': [row['tasks'] for row in bench['scaling']],
        'note': 'Synthetic data only. Usability (SUS) and effectiveness results require real participants.',
    }
    (EVIDENCE_DIR / 'evidence_index.json').write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding='utf-8')
    lines = ['# Evidence index', '', f"Generated {index['generated_at_local']} with `python -m evaluation.run_all`.", '',
             f"* Automated tests: {tests['passed']}/{tests['tests']} passed ({tests['seconds']} s) — "
             '`pytest_report.xml`, `pytest_output.txt`',
             '* AI features — `ai_feature_evaluation.md/.json` (first run before fixes in `run1_before_fixes/`)',
             '* Functional tests — `functional_tests.md/.csv`', '* Integration tests — `integration_tests.md/.csv`',
             '* Non-functional tests — `non_functional_tests.md/.csv`', '* Performance — `performance_benchmark.md/.json`',
             '', markdown_table(ai['summary'], ['Feature', 'Scenario cases', 'Passed', 'Agreement (%)']), '',
             markdown_table([{'Suite': k, **v} for k, v in summary.items()], ['Suite', 'Pass', 'Fail', 'Pending', 'total'])]
    (EVIDENCE_DIR / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'Done in {(datetime.now() - started).seconds} s. See docs/evidence/README.md')


if __name__ == '__main__':
    main()
