# Creating and using the two Google Forms

The script [`evaluation/forms/create_forms.gs`](../evaluation/forms/create_forms.gs) creates both forms in your
Google account in one run:

| Form | Purpose | Time for a respondent |
|---|---|---|
| **StudyFlow AI: user evaluation** | RO3. Participants try the public app, report how each of the tasks T1–T8 went, then answer the SUS (10 items), eight ratings of the AI features, confidence before and after, and optional comments | 20–25 minutes |
| **StudyFlow AI: requirement survey** | Checks the requirements FR1–FR6 with students: problems they face, how important each feature is, reminder and session preferences | about 5 minutes |

Neither form collects e-mail addresses, names or student IDs. Both start with a consent question, and anyone who
answers "No" goes straight to the end.

## 1. Create the forms (about 3 minutes)

1. Sign in to the Google account that should own the forms, then open <https://script.google.com>.
2. Click **New project**. Delete the sample code, paste the whole of `create_forms.gs`, and click **Save**.
3. Line 21 already contains the public address of the app, `https://studyflow-ai-cp2.streamlit.app`
   (see [DEPLOYMENT.md](DEPLOYMENT.md)). Change it only if the address changes.
4. In the toolbar, choose the function **createAllForms** and click **Run**.
5. Google asks for permission the first time: **Review permissions** → choose your account → **Allow**.
   (If you see "Google hasn't verified this app", click **Advanced** → **Go to Untitled project**. The script is
   yours, so this warning is expected.)
6. Open **Execution log**. For each form it shows:
   - **Share this link**: the address to send to participants;
   - **Edit the form**: to check or change the questions;
   - **Responses sheet**: the Google Sheet that collects the answers.

Open each form once with **Preview** (the eye icon) to check it before you share it. If Google Forms shows a
**Publish** button at the top of the editor, click it so that people can respond.

## 2. Collect responses

- **User evaluation:** aim for 10–15 students. Send the share link; the form itself gives them the app link and
  the eight tasks. Put the form link into the app as well, so the sidebar shows a **Give feedback** button: set
  `STUDYFLOW_FEEDBACK_URL` in the app's secrets (DEPLOYMENT.md, step 3). (Versions up to 1.11; version 1.12
  removed the button after the evaluation.)
- **Requirement survey:** any number of students; 30 or more gives clearer percentages.
- In the form, **Responses → Not accepting responses** closes a form when you are done.

## 3. Turn the responses into results

1. Open the responses sheet → **File → Download → Comma-separated values (.csv)**.
2. In the app folder, run:

```powershell
python -m evaluation.google_forms evaluation --input "C:\path\to\user evaluation (responses).csv"
python -m evaluation.analyze_user_survey --input data/user_evaluation_responses.csv
python -m evaluation.google_forms requirements --input "C:\path\to\requirement survey (responses).csv"
```

| Output | Contents |
|---|---|
| `docs/evidence/user_evaluation_summary.json` | SUS: n, mean, median, SD, range; mean task success; confidence before/after |
| `docs/evidence/user_evaluation_details.json` | Success rate of each task T1–T8, the eight AI-feature ratings, participant profile |
| `docs/evidence/requirement_survey_summary.json` | Profile, problem ratings, importance of each feature (FR1–FR6) and its ranking, preferences |
| `data/*_open_answers.csv` | The free-text answers, for your own thematic analysis |

The raw responses (`*responses*.csv`) and the free-text answers (`data/*_open_answers.csv`) are git-ignored, so they
never end up on GitHub. The three JSON files hold only anonymised totals and averages; they are published, shown in
the app's Evaluation Centre (section 4) and turned into [SURVEY_RESULTS.md](SURVEY_RESULTS.md) by
`python -m evaluation.survey_report`. Only people who agreed to take part are counted.

## Notes

- The importer finds questions by their wording. You can edit help texts freely, but keep the key words of each
  question, and keep the SUS statements exactly as they are (the SUS is a standard questionnaire).
- Results are self-reported, unsupervised use; the report treats them as exploratory.
