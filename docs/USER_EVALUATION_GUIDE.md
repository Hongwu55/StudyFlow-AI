# User evaluation kit (RO3) — usability and perceived productivity support

This kit supports CP2 sections 3.6.5–3.6.6 and 4.5. **No participant data is included or generated.**
Obtain your supervisor's approval (and any faculty ethics/consent requirement) before recruiting.

## 0. How the evaluation is run (December 2026)
The evaluation runs **remotely and unsupervised**: participants open the public test website
([DEPLOYMENT.md](DEPLOYMENT.md)) and the Google Form ([GOOGLE_FORMS.md](GOOGLE_FORMS.md)) side by side, carry out
the tasks T1–T8 with the pre-loaded fictional data, record for each task whether they completed it, and then answer
the questionnaire (consent, profile, SUS, AI-feature ratings, comments). Ethics approval was confirmed as not
required by the student; the consent question and the anonymous design below still apply. Task success is
therefore self-reported, and completion time is a single self-estimate for all eight tasks. The supervised design
in sections 1–4 remains valid for any in-person sessions.

## 1. Design
* **Participants:** 10–15 university students (voluntary, not connected to grades). Five or more already reveal most
  usability problems; 10+ gives a more stable SUS mean.
* **Setting:** 20–30 minutes per participant, in person or online (screen sharing), on the researcher's computer with
  fresh demo data (`Load sample demo records`). Participants must not enter personal or confidential information.
* **Measures (CP1 Table 5):** task success rate and completion time (observer), System Usability Scale (SUS),
  perceived usefulness, trust and clarity (1–5), confidence in managing deadlines before and after (1–5),
  open-ended feedback, plus the app's own interaction indicators (Productivity Insights page).
* **Identifiers:** use codes P01, P02 … only. Do not record names, student IDs, e-mails or phone numbers.

## 2. Consent text (read or show before starting)
> You are invited to test a student productivity prototype for a final-year capstone project. Participation is
> voluntary and you may stop at any time without giving a reason. The session takes about 25 minutes. You will use
> fictional tasks only. We record whether each task was completed, how long it took, and your questionnaire answers,
> under a code (e.g. P07). No names or contact details are stored, and results are reported only as group summaries.
> Do you agree to take part?  ☐ Yes  ☐ No

## 3. Pre-session questions (Google Form section B)
1. Year of study (Year 1 / 2 / 3 / 4 / Postgraduate)  2. Programme area (Computing / Engineering / Business / Other)
3. Tools currently used to plan study (paper, phone calendar, Notion/Todoist, none, other)
4. "I feel confident managing my assignment deadlines." 1 (strongly disagree) – 5 (strongly agree) → `confidence_before_1to5`

## 4. Scripted tasks (observer records success 0/1 and time in seconds)
| ID | Task given to the participant | Success criterion |
|---|---|---|
| T1 | Add the assignment "Marketing report", due next Friday 17:00, 3 hours, importance 4. | Task saved with correct details |
| T2 | Change its deadline to next Monday 12:00. | Deadline updated |
| T3 | Find which task the system recommends first and explain why. | Names the top task and one reason |
| T4 | Add a fixed class tomorrow 10:00–12:00, then generate a study schedule and save the suggested blocks. | Blocks saved, none during the class |
| T5 | Open the weekly calendar and say what is planned for tomorrow. | Reads tomorrow's agenda correctly |
| T6 | In the chatbot, ask what is due this week and check it against the task list. | Correct answer obtained |
| T7 | Using the chatbot only, add "Quiz revision due Thursday 8pm" and confirm it. | Task appears in Task Management |
| T8 | Find a reminder, then snooze or dismiss it. | Reminder handled |

`task_success_pct` = successful tasks ÷ 8 × 100.

## 5. System Usability Scale (Brooke, 1996) — Google Form section C
Response scale for every item: 1 = Strongly disagree … 5 = Strongly agree. Keep the wording and order unchanged.
1. I think that I would like to use this system frequently.
2. I found the system unnecessarily complex.
3. I thought the system was easy to use.
4. I think that I would need the support of a technical person to be able to use this system.
5. I found the various functions in this system were well integrated.
6. I thought there was too much inconsistency in this system.
7. I would imagine that most people would learn to use this system very quickly.
8. I found the system very cumbersome to use.
9. I felt very confident using the system.
10. I needed to learn a lot of things before I could get going with this system.

Scoring (done by the script): odd items contribute (answer − 1), even items (5 − answer); sum × 2.5 = 0–100.
Interpretation: 68 is the commonly cited average; ≥ 80 is good (Bangor et al., 2009; Lewis, 2018).

## 6. Perceived effectiveness — Google Form section D (1–5 agreement)
1. The priority recommendations helped me decide what to do first. 2. The suggested schedule was realistic.
3. The reminders would help me avoid missing deadlines. 4. The chatbot answers were accurate and useful.
5. I understood why the system made its recommendations (clarity). 6. I would trust the recommendations (trust).
7. "After using StudyFlow AI, I feel confident managing my assignment deadlines." → `confidence_after_1to5`
8. Overall usefulness → `usefulness_1to5`.
Open questions: most useful feature; most confusing part; one improvement; any recommendation you disagreed with.

## 7. Recording and analysis
1. Download the responses sheet as CSV and run
   `python -m evaluation.google_forms evaluation --input "<file>.csv"`. It writes
   `data/user_evaluation_responses.csv` (and per-task details) with the columns of
   `data/user_evaluation_template.csv`: `participant_code, SUS1…SUS10, task_success_pct, usefulness_1to5,
   confidence_before_1to5, confidence_after_1to5, feedback`.
2. Run `python -m evaluation.analyze_user_survey --input data/user_evaluation_responses.csv`. It writes only aggregate
   statistics to `docs/evidence/user_evaluation_summary.json` (anonymised totals only, so it is published; the raw CSV
   stays git-ignored). NFT02 in `python -m evaluation.verification` then reports the mean SUS automatically, and
   `python -m evaluation.survey_report` rewrites [SURVEY_RESULTS.md](SURVEY_RESULTS.md).
3. Report n, mean, median, SD and range of SUS; task success per task; mean before/after confidence with the paired
   difference; themes from the open answers. Treat findings as exploratory (small sample, short session, no control
   group); do not claim grade or long-term productivity improvements.

## 8. Optional field use (effectiveness indicators)
If participants use the app for 1–2 weeks with their own planning (still avoiding sensitive details), ask them to send
the JSON from **Productivity Insights → Download insights**. It contains only counts and rates (tasks completed,
overdue, on-time rate, plan coverage, recommendation acceptance, reminder acceptance, chatbot use) and no task text.
