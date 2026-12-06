| Test ID | Requirement | Function | Expected output | Actual output | Status |
|---|---|---|---|---|---|
| FT01 | FR1 | Create a task with all attributes | Task stored with title, description, deadline, duration, category, importance, difficulty, status | Task #1 saved; 8/8 attributes stored; deadline 2026-12-09T23:00; status 'Not started' | Pass |
| FT02 | FR1 | Validate task input | Empty/151-char title, duration 10, importance 6, difficulty 0, unknown category/status and time-zone-aware deadline are rejected with a message; nothing stored | 8/8 invalid inputs rejected; 0 rows stored | Pass |
| FT03 | FR1 | Edit a task | New deadline and importance saved; change logged with field names | deadline 2026-12-11T12:00, importance 5, logged fields ['deadline', 'importance', 'status'] | Pass |
| FT04 | FR1 | Mark a task completed | Status Completed with completion time; future study sessions released | status Completed; completed_at set=True; remaining sessions 0 | Pass |
| FT05 | FR1 | Delete a task | Task, its sessions and its active reminders removed | task exists=False; sessions 0; active reminders 0 | Pass |
| FT06 | FR1 | Search and filter tasks | Keyword 'lab' and status filter return only matching tasks | search → ['Database lab exercise']; Completed filter → ['Complete introductory reading'] | Pass |
| FT07 | FR1 | Dashboard monitoring metrics | Seeded data: total 7, active 6, completed 1, overdue 1, due in 7 days 4 | total 7, active 6, completed 1, overdue 1, due_next_7_days 4 | Pass |
| FT08 | FR2 | Explainable priority score | Every active task has score 0–100, level, reason text and five factor contributions summing to the score | 6/6 tasks fully explained (top: Software Engineering assignment, 81.5) | Pass |
| FT09 | FR2 | Priority ranking order | Task due in 10 h (importance 5) first and High; task due in 20 days (importance 2) last and Low | Due tonight (High) > Due in 3 days (High) > Due in 20 days (Low) | Pass |
| FT10 | FR4 | Generate personalised schedule | Blocks only inside study hours, before deadlines, outside fixed events, with breaks; 0 violations | 13 blocks, 765/825 min (92.7%), strategy Priority-first, 0 violation(s) | Pass |
| FT11 | FR4 | Accept recommended blocks (all-or-nothing) | A batch containing one block that overlaps a class is rejected entirely; a valid batch is saved | mixed batch refused=True, rows after refusal 0; valid batch saved 1 | Pass |
| FT12 | FR4 | Adjust (reschedule) a saved session | Move to a free slot succeeds; move onto a fixed event is refused | valid move applied=True; move onto lecture refused=True | Pass |
| FT13 | FR4/FR6 | Manage fixed commitments | Valid class saved; overlapping class and end-before-start refused | saved 1; overlap refused=True; reversed times refused=True | Pass |
| FT14 | FR4 | Study-time preferences | 09:00–17:00 with 10-min break saved and respected by the planner; invalid window/break refused | saved 09:00–17:00; invalid refused=True; 5 blocks inside window=True | Pass |
| FT15 | FR3 | Generate adaptive reminders | High task → reminders 24 h, 3 h, 30 min before; saved session → reminder at the lead time | deadline leads [1440, 180, 30]; session reminder at ['2026-12-08T09:45'] | Pass |
| FT16 | FR3 | Respond to reminders | Acknowledge, dismiss and 15-min snooze recorded; 7-min snooze refused | states ['Acknowledged', 'Dismissed', 'Snoozed']; invalid snooze refused=True | Pass |
| FT17 | FR3 | Reminder preferences | Disabled reminders and quiet hours show no notifications | quiet-hours 0, morning 2, disabled 0 shown | Pass |
| FT18 | FR5 | Chatbot: which task first? | Answer names the top-ranked task from the database | mode offline, intent priority; top task 'Software Engineering assignment' in answer=True | Pass |
| FT19 | FR5 | Chatbot: upcoming deadlines | 'What is due this week?' lists the 4 open tasks due within 7 days and no later task | 4/4 expected tasks listed; later task excluded=True | Pass |
| FT20 | FR5 | Chatbot: schedule suggestion | Answer shows a conflict-free preview of study blocks and saves nothing | intent schedule_suggestion; first suggested block 'Software Engineering assignment' shown; saved sessions 0 | Pass |
| FT21 | FR5 | Chatbot: add a task in natural language | 'Add task Physics lab report due Friday 5pm' → confirmation first; after confirming, task due 11 Dec 17:00 | mode confirmation; rows before confirm 0; saved 'Physics lab report' due 2026-12-11T17:00 | Pass |
| FT22 | FR5 | Chatbot: update task status | 'Mark task #1 complete' → confirmation, then Completed | mode confirmation; status before confirm 'Not started', after 'Completed' | Pass |
| FT23 | FR6 | Weekly calendar view | Week contains every class, saved session and open deadline in the week | {'Fixed event': 6, 'Study session': 5, 'Deadline': 4}; expected deadlines 4 | Pass |
| FT24 | FR6 | Daily agenda view | Tuesday's agenda lists tutorial, sessions and deadlines in time order | 6 items on 2026-12-08; chronological=True; first 'Software Engineering assignment' | Pass |
| FT25 | CP1 Table 5 | Productivity insights | Completion, on-time, plan-coverage, recommendation- and reminder-acceptance rates computed from activity | completion 14.3%, plan coverage 33.3%, acceptance 30.8% | Pass |
| FT26 | CP1 §3.11 | Export and erase personal data | Export holds all 7 tables; erase refused without DELETE; erase with DELETE leaves 0 records | exported tables 7; refusal=True; erased 21; left 0 | Pass |
| FT27 | CP1 Table 5 | Evaluation tools (SUS and audit) | SUS of all-neutral answers = 50 and ideal answers = 100; audit runs 7 checks, all PASS on seeded data | SUS neutral 50.0, ideal 100.0; audit 7/7 PASS | Pass |
