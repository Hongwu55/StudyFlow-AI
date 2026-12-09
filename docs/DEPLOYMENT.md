# Public test deployment (Streamlit Community Cloud)

**Live site:** <https://studyflow-ai-cp2.streamlit.app> (deployed 4 December 2026 from `Hongwu55/StudyFlow-AI`, branch `main`, main file `deploy/streamlit_app.py`).

StudyFlow AI is a single-user local prototype. For the user evaluation it can also run as a public website, so
participants can test it from their own computer or phone without installing anything. The free
[Streamlit Community Cloud](https://streamlit.io/cloud) hosts the app straight from the GitHub repository.

## What changes in the public test version

The website runs the entry point `deploy/streamlit_app.py`, which switches on public mode (`STUDYFLOW_PUBLIC_DEMO = "1"`, see `src/public_mode.py`) and uses `deploy/.streamlit/config.toml`, so that the hosting service can reach the app. Running `streamlit run app.py` on your own computer is unchanged and stays localhost-only.

| Local prototype | Public test version |
|---|---|
| One SQLite file on your computer | A private, temporary database for each visitor, chosen by a random code kept only in the visitor's own browser (since version 1.15.1 it is no longer in the page address, and a `?s=…` code in an old link is ignored). Refreshing the page keeps the data; anyone who opens the same link in another browser gets their own database |
| Starts empty | Starts with the fictional demo tasks and classes used by the test tasks T1–T8 |
| Data kept until you delete it | The server copy is deleted after 24 hours without use; a copy kept in the visitor's own browser brings the data back after that, and after a server restart |
| Optional live LLM mode with your API key | Live LLM mode is off; visitors are never asked for a key |
| — | A notice asks visitors to use made-up tasks only. During the user evaluation (4–6 December 2026) the sidebar also listed the test tasks and linked to the questionnaire; version 1.12 removed both after the evaluation |

## Steps

1. **GitHub:** the app folder is the repository (see the repository link in the report). Changes reach the
   website after `git push`.
2. **Create the app:** open <https://share.streamlit.io>, click **Continue with GitHub** and allow access.
   Then **Create app → Deploy a public app from GitHub** and fill in:
   - Repository: `<your GitHub name>/StudyFlow-AI`, Branch: `main`, Main file path: `deploy/streamlit_app.py`
   - App URL: choose a short name, for example `studyflow-ai`
3. **Advanced settings:** Python version **3.12 or newer** (the live site uses the default, 3.14). In **Secrets**, paste:

   ```toml
   STUDYFLOW_FEEDBACK_URL = "https://forms.gle/your-evaluation-form"
   ```

   (Public mode is already on through the entry point; adding `STUDYFLOW_PUBLIC_DEMO = "1"` as well does no harm.)

   Use the share link of the user-evaluation form ([GOOGLE_FORMS.md](GOOGLE_FORMS.md)). You can change secrets
   later in the app's **Settings → Secrets**; the app restarts by itself.
4. Click **Deploy**. The first start takes 2–5 minutes. Open the address, check the 🧪 notice, the test tasks in
   the sidebar and the **Give feedback** button (versions up to 1.11; version 1.12 removed them after the evaluation).

## Good to know

- A free app that has had no visitors for about 12 hours goes to sleep. The first visitor then sees a
  "wake up" button, and the app starts again within a minute. Open it yourself shortly before a session.
- The hosting gives about 1 GB of memory, enough for 10–20 people at the same time. The Evaluation Centre's
  "Run all AI scenarios" button is the heaviest action, so the test tasks do not use it.
- Since version 1.7 the chatbot's language model is downloaded on the first visit after a restart (141 MB from the
  GitHub release named in `models/studyflow-nlu.json`, SHA-256 checked; this needs the release to exist) and then
  takes about 0.5 GB of memory, shared by all visitors. The rules answer until it has loaded. If the app runs out of
  memory, add `STUDYFLOW_NLU = "off"` to **Secrets**: the chatbot then works with its rules only, as before 1.7.
- Restarting, rebooting or updating the app (and the app going to sleep) clears the visitor databases on the
  server. Since version 1.4 the app keeps a compressed copy of each visitor's data in their own browser
  (`localStorage`, `src/browser_backup.py`) and restores it when the server no longer has it, so deleted records
  stay deleted and new records are kept. The copy belongs to that browser: another browser or device, or a
  private window, starts with the demo records. Clearing the browser's site data removes the copy.
- To take the website down after the evaluation, open the app's menu at share.streamlit.io → **Delete**.
- After deploying, put the app address into `Document_Sources/report/report_config.json` (`app_url`) and the
  Google Form (line 21 of `create_forms.gs`, or edit the form), so the report and the form show the real link.
