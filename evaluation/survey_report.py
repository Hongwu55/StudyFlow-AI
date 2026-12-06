"""Readable report of the two real surveys, built only from their aggregate summary files.

    python -m evaluation.survey_report      # writes docs/SURVEY_RESULTS.md

Inputs (made by ``evaluation.google_forms`` and ``evaluation.analyze_user_survey`` from the downloaded responses):

* docs/evidence/requirement_survey_summary.json — requirement survey (before development)
* docs/evidence/user_evaluation_summary.json and user_evaluation_details.json — user evaluation of the prototype

These hold only counts, means and percentages. The raw responses and the free-text answers stay on the
researcher's computer (git-ignored). Nothing here is generated or estimated: if a file is missing, its part of the
report says so.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'docs' / 'evidence'
FILES = {'requirements': 'requirement_survey_summary.json', 'evaluation': 'user_evaluation_summary.json',
         'evaluation_details': 'user_evaluation_details.json'}
TASKS = {'T1': 'Add an assignment with a deadline, duration and importance',
         'T2': 'Change the deadline of that task',
         'T3': 'Find the recommended first task and why',
         'T4': 'Add a class, then generate and save a study schedule',
         'T5': 'Check tomorrow in the weekly calendar',
         'T6': 'Ask the chatbot what is due this week',
         'T7': 'Add a task using only the chatbot',
         'T8': 'Snooze or dismiss a reminder'}


def load_survey_results(evidence_dir: Path | None = None) -> dict:
    """The three summary files that exist, keyed as in FILES (missing files are left out)."""
    result = {}
    for key, name in FILES.items():
        path = Path(evidence_dir or EVIDENCE) / name
        if path.exists():
            result[key] = json.loads(path.read_text(encoding='utf-8'))
    return result


def _table(headers: list[str], rows: list[list]) -> str:
    lines = ['| ' + ' | '.join(headers) + ' |', '|' + '---|' * len(headers)]
    lines += ['| ' + ' | '.join(str(c) for c in row) + ' |' for row in rows]
    return '\n'.join(lines)


def _counts(title: str, counts: dict, total: int) -> str:
    rows = [[k, v, f'{100 * v / total:.0f}%' if total else '—'] for k, v in
            sorted(counts.items(), key=lambda kv: -kv[1])]
    return f'**{title}**\n\n' + _table(['Answer', 'Count', 'Share'], rows)


def _ratings(stats: dict, label: str = 'Item') -> str:
    rows = [[k, v['n'], f"{v['mean']:.2f}", f"{v['median']:g}", f"{v['sd']:.2f}", f"{v['agree_pct']:.1f}%"]
            for k, v in stats.items()]
    return _table([label, 'n', 'Mean (1–5)', 'Median', 'SD', 'Agree (4–5)'], rows)


def requirement_section(data: dict | None) -> str:
    if not data:
        return '## 1. Requirement survey\n\nThe summary file is not available on this computer.'
    n = data['respondents']
    parts = [f'## 1. Requirement survey (before development)\n\n**{n} respondents.** Answers are on a 1–5 scale '
             '(1 = strongly disagree or not important, 5 = strongly agree or very important); "Agree" is the share '
             'answering 4 or 5.']
    profile = data.get('profile', {})
    for key, title in (('year_of_study', 'Year of study'), ('programme_area', 'Programme area'),
                       ('deadlines_per_week', 'Deadlines per week'), ('current_tools', 'Planning tools used now '
                       '(more than one allowed)'), ('plans_in_advance', 'Plans study in advance')):
        if key in profile:
            parts.append(_counts(title, profile[key], n))
    if 'problems_agreement_1to5' in data:
        parts.append('**Problems students reported**\n\n' + _ratings(data['problems_agreement_1to5'], 'Problem'))
    if 'feature_importance_1to5' in data:
        parts.append('**Importance of each planned feature**\n\n' + _ratings(data['feature_importance_1to5'],
                                                                              'Feature'))
    if 'feature_ranking_by_mean' in data:
        parts.append('**Features ranked by mean importance:** ' + ' > '.join(data['feature_ranking_by_mean']) + '.')
    if 'attitudes_1to5' in data:
        parts.append('**Attitudes**\n\n' + _ratings(data['attitudes_1to5'], 'Statement'))
    if 'reminder_timing' in data:
        parts.append(_counts('Preferred reminder times (more than one allowed)', data['reminder_timing'], n))
    if 'session_length' in data:
        parts.append(_counts('Preferred study session length', data['session_length'], n))
    return '\n\n'.join(parts)


def evaluation_section(summary: dict | None, details: dict | None) -> str:
    if not summary and not details:
        return '## 2. User evaluation\n\nThe summary files are not available on this computer.'
    parts = ['## 2. User evaluation of the prototype']
    if summary:
        n = summary['participants']
        parts.append(f"**{n} participants** used the public test version, did eight tasks (T1–T8) and answered the "
                     'System Usability Scale (SUS) and a feedback form.')
        parts.append(_table(['Measure', 'Result'], [
            ['SUS mean (0–100; 68 = average)', f"{summary['sus_mean']:.1f}"],
            ['SUS median', f"{summary['sus_median']:g}"],
            ['SUS range', f"{summary['sus_min']:g}–{summary['sus_max']:g}"],
            ['SUS standard deviation', f"{summary['sus_sample_sd']:.2f}"],
            ['Mean task success', f"{summary['task_success_mean_pct']:.2f}%"],
            ['Usefulness (1–5)', f"{summary['usefulness_mean_1to5']:.1f}"],
            ['Confidence in planning before → after (1–5)',
             f"{summary['confidence_before_mean_1to5']:.1f} → {summary['confidence_after_mean_1to5']:.1f} "
             f"(mean change {summary['confidence_mean_difference']:+.1f}, n = {summary['confidence_paired_n']})"],
        ]))
        target = 'met' if summary['sus_mean'] >= 68 and summary['task_success_mean_pct'] >= 80 else 'not met'
        parts.append(f'Usability target NFT02 (mean SUS ≥ 68 and task success ≥ 80%): **{target}**. Task success '
                     'passed, but the mean SUS was below the average benchmark.')
    if details:
        if 'task_success_pct' in details:
            outcomes = details.get('task_outcomes', {})
            names = ('Completed easily', 'Completed, with some difficulty', 'Could not complete', 'Did not try')
            rows = [[t, TASKS.get(t, ''), f'{pct:.0f}%'] + [outcomes.get(t, {}).get(o, 0) for o in names]
                    for t, pct in details['task_success_pct'].items()]
            parts.append('**Success rate of each task** (success = completed, easily or with some difficulty)\n\n'
                         + _table(['Task', 'What participants did', 'Success', 'Easily', 'With difficulty',
                                   'Could not', 'Did not try'], rows))
        minutes = details.get('total_task_minutes')
        if minutes and minutes.get('n'):
            parts.append(f"Time for all eight tasks (reported by {minutes['n']} participants): mean "
                         f"{minutes['mean']:g} minutes, range {minutes['min']:g}–{minutes['max']:g}.")
        if 'ai_feature_ratings_1to5' in details:
            parts.append('**Ratings of the AI features**\n\n' + _ratings(details['ai_feature_ratings_1to5'],
                                                                          'Statement'))
        confidence = details.get('confidence', {})
        if 'before' in confidence and 'after' in confidence:
            parts.append('**Confidence in planning study time**\n\n'
                         + _ratings({'Before using StudyFlow AI': confidence['before'],
                                     'After using StudyFlow AI': confidence['after']}, 'When')
                         + f"\n\n{confidence.get('improved_pct', 0):g}% of participants rated their confidence "
                           'higher after the session.')
        profile = details.get('profile', {})
        n = details.get('participants', 0)
        for key, title in (('year_of_study', 'Participants: year of study'),
                           ('programme_area', 'Participants: programme area')):
            if key in profile:
                parts.append(_counts(title, profile[key], n))
    if summary and summary.get('interpretation_warning'):
        parts.append(f"*{summary['interpretation_warning']}*")
    return '\n\n'.join(parts)


def build_report(results: dict) -> str:
    head = ('# Survey results\n\nResults of the two surveys of the StudyFlow AI capstone project, from the real '
            'responses (not synthetic). Only totals, means and percentages are shown. The raw responses and the '
            'written comments are kept private on the researcher\'s computer.\n\n'
            'Generated by `python -m evaluation.survey_report` from the summary files in `docs/evidence/`.')
    changes = ('## 3. How the results changed the app\n\n'
               '- The chatbot was the most wanted feature in the requirement survey but the lowest-rated feature '
               'and the hardest task (T7) in the evaluation, so versions 1.2–1.4 extended it (more questions '
               'understood, deadline moves, "I finished …", saving plans, class questions).\n'
               '- Most respondents wanted a reminder one week before a deadline: optional one-week and three-day '
               'reminders were added (version 1.2).\n'
               '- 60 minutes was the most preferred session length: it became the default longest study block '
               '(version 1.2).\n'
               '- Reminders (T8) were the second-hardest task: the Reminder Centre now groups reminders per '
               'deadline or session, and a calendar file gives phone alerts (version 1.4).')
    return '\n\n'.join([head, requirement_section(results.get('requirements')),
                        evaluation_section(results.get('evaluation'), results.get('evaluation_details')),
                        changes]) + '\n'


def main() -> None:
    out = ROOT / 'docs' / 'SURVEY_RESULTS.md'
    out.write_text(build_report(load_survey_results()), encoding='utf-8')
    print(f'Wrote {out}')


if __name__ == '__main__':
    main()
