"""Analyze ACTUAL, consented, anonymized CP2 post-use questionnaire results.

Example: python -m evaluation.analyze_user_survey --input data/user_evaluation_responses.csv
No input => shows usage and exits; never fabricates participants or scores.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from src.evaluation_service import analyze_sus_responses


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path,help='CSV containing SUS1..SUS10, optional numeric indicators')
    parser.add_argument('--output',type=Path,default=Path('docs/evidence/user_evaluation_summary.json'))
    args=parser.parse_args()
    if not args.input.is_file():
        parser.error(f'Input file not found: {args.input}')
    with args.input.open('r',encoding='utf-8-sig',newline='') as file:
        rows=list(csv.DictReader(file))
    try:
        stats=analyze_sus_responses(rows)
    except ValueError as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(stats,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps(stats,indent=2,ensure_ascii=False))
    print(f'\nSummary saved to {args.output}. Raw participant responses were not copied.')


if __name__=='__main__':
    main()
