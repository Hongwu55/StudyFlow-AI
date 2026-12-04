# Stage 1 Supervisor Demonstration Script (5–7 minutes)

**Opening (20 seconds)**  
“This is Stage 1 of my CP2 project, an AI-Powered Student Productivity and Schedule Management System. My priority was to establish the reliable data and task-management foundation required by the intelligent features planned for later stages.”

**1. Architecture (30 seconds)**  
“The local web interface uses Streamlit, the application service layer validates and processes user actions, and SQLite persists tasks, fixed calendar events and study preferences. The modules are separated so AI prioritization, recommendations and the chatbot can be added without rewriting task CRUD.”

**2. Dashboard (40 seconds)**  
Show the total, active, completed and overdue metrics and the upcoming task table.

**3. Task management (2 minutes)**  
Create an assignment with title, description, deadline, importance, difficulty and estimated duration. Show it on the list. Edit its deadline and status. Mark the task complete and show the updated dashboard numbers. Point out that importance is manual at this stage; automated prioritization is next.

**4. Schedule foundation (1 minute)**  
Create a fixed lecture event. Attempt an overlapping event to show the validation message. Explain how the later scheduling algorithm will exclude blocked time.

**5. Preferences and persistence (1 minute)**  
Change preferred study hours and break length. Restart the app or refresh the page to show the values are stored in SQLite.

**6. Tests and next stage (1 minute)**  
Show `python -m pytest -q` in a terminal. Briefly explain the covered logic and emphasize that later phases add the priority model, schedule generation, adaptive reminders, and LLM integration. Explicitly state that those modules have not been claimed as implemented.

## Questions supervisor may ask

**Why Streamlit?** Fast Python-native prototyping consistent with the CP1 proposal; keeps the project feasible for one student.

**What is AI in Stage 1?** Stage 1 is the foundation; it deliberately does not make any AI inference yet. Later stages apply the weighted scoring model, constraint-based scheduling and LLM chatbot.

**Why fixed events now?** They are hard constraints for the future schedule recommendation component. Preventing overlaps early reduces the risk of invalid input data.

**Can students use it?** For a single-user local demo, yes after installing dependencies. It is not security-hardened for public multi-user deployment and has not yet been user-tested.

**What did you verify?** Twenty-two automated backend tests passed in the development environment; the browser interface must be checked on the demo computer.
