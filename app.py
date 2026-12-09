"""StudyFlow AI — AI-Powered Student Productivity and Schedule Management System.

Capstone Project 2 final prototype (single-user, local). Launch with:
    streamlit run app.py
All deadlines, events, academic tasks (planned time) and reminders use Asia/Kuala_Lumpur (MYT) time.
"""
from __future__ import annotations

import csv
import json
import os
import sqlite3
from datetime import date, datetime, time, timedelta
from io import StringIO
from math import ceil, floor
from textwrap import dedent
from time import time as unix_time

import altair as alt
import pandas as pd
import streamlit as st

from src.calendar_service import SPARE_TIME, calendar_items, day_agenda, day_timeline, ics_export
from src.chatbot_service import (ChatbotError, after_change_follow_ups, answer_question, apply_action,
                                 is_local_endpoint, llm_settings, pending_summary, schedule_preview)
from src.data_service import export_all_data, reset_all_data
from src.evaluation_service import read_only_audit, sus_score
from src.event_service import EVENT_TYPES, create_event, delete_event, list_events, update_event
from src.insights_service import productivity_insights
from src.preference_service import (DEFAULT_DAILY_MINUTES, STUDY_PRESETS, WEEKDAY_NAMES, get_preferences,
                                    set_preferences)
from src.priority_service import HIGH_THRESHOLD, MEDIUM_THRESHOLD, WEIGHTS, rank_tasks
from src.reminder_service import (SNOOZE_OPTIONS, due_reminders, get_reminder_settings,
                                  is_quiet_hour, list_reminders, respond_to_reminder,
                                  set_reminder_settings, sync_reminders)
from src.scheduling_service import (DEFAULT_BLOCK_MINUTES, daily_limit, delete_study_block, done_minutes, event_gap,
                                    generate_schedule, list_study_blocks, reschedule_study_block,
                                    save_study_blocks, set_block_done)
from src import browser_backup, nlu_service, public_mode
from src.security import attempt_unlock, configured_passcode, lockout_remaining
from src.storage import TIME_ZONE, init_db, local_now, record_activity, set_database_resolver
from src.task_service import (ACTIVITY_ICONS, CATEGORIES, DO_ASSIGNMENT, OTHER_TASK, STATUSES, STUDY_REVISE,
                              calculate_metrics, create_task, delete_tasks, due_soon,
                              find_duplicates, get_task, list_tasks, set_task_status, update_task)

APP_NAME = 'StudyFlow AI'
PAGE_TITLE = 'MyAI Schedule'          # version 1.13: the browser tab title
HOME_HEADING = 'AI-Powered Student Productivity and Schedule Management System'
APP_VERSION = '1.15.1 (CP2 final)'
# Version 1.10: planned academic tasks are coloured by what they are for (Do assignment / Study / revise / Other).
KIND_COLOURS = {'Fixed event': '#94A3B8', 'Do assignment': '#2563EB', 'Study / revise': '#B45309',
                'Other task': '#0F766E', 'Deadline': '#DC2626'}
NOW_COLOUR = '#EA580C'


def shown_kind(item: dict) -> str:
    """'Fixed event', 'Deadline', or the activity of a planned academic task (version 1.10)."""
    return item.get('activity') or item['kind']


def block_type(block: dict) -> str:
    """'📝 Do assignment' for a planned or suggested block (version 1.10)."""
    kind = block.get('activity') or OTHER_TASK
    return f'{ACTIVITY_ICONS[kind]} {kind}'
DATA_ERRORS = (ValueError, LookupError, sqlite3.Error)


# ----------------------------------------------------------------------------- helpers
def join_datetime(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock)


def flash_success(message: str) -> None:
    st.session_state['flash_message'] = message
    st.rerun()


def view_switch(key: str, labels: tuple[str, ...]) -> int:
    """Keyed, horizontal page switch used instead of st.tabs.

    st.tabs returns to the first tab whenever the page reruns (for example after deleting a task), which a
    participant in the user evaluation reported as confusing. A keyed radio keeps the chosen view.
    """
    choice = st.radio('View', labels, horizontal=True, key=key, label_visibility='collapsed')
    return labels.index(choice)


def render_flash() -> None:
    message = st.session_state.pop('flash_message', None)
    if message:
        st.success(message)


def fmt_dt(value: str | datetime) -> str:
    moment = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return moment.strftime('%a %d %b %Y, %I:%M %p')


def iso_minutes(value) -> str:
    """A date-time cell from the plan editor (Timestamp, datetime or text) as 'YYYY-MM-DDTHH:MM'."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ''
    if isinstance(value, str):
        text = value.strip().replace(' ', 'T')
        try:
            return datetime.fromisoformat(text).isoformat(timespec='minutes')
        except ValueError:
            return text
    return pd.Timestamp(value).to_pydatetime().replace(tzinfo=None).isoformat(timespec='minutes')


def show_table(rows, **kwargs) -> None:
    st.dataframe(rows, hide_index=True, width='stretch', **kwargs)


# Version 1.3: one colour per status, used everywhere a task status is shown (icon + word, never colour alone).
STATUS_BADGES = {'Overdue': '🔴 Overdue', 'Due soon': '🟠 Due soon', 'Upcoming': '🔵 Upcoming',
                 'Completed': '✅ Completed'}
STATUS_LEGEND = '🔴 Overdue · 🟠 Due within 2 days · 🔵 Upcoming · ✅ Completed'


def deadline_status(task: dict, now: datetime) -> str:
    if task['status'] == 'Completed':
        return 'Completed'
    due = datetime.fromisoformat(task['deadline'])
    if due < now:
        return 'Overdue'
    if due <= now + timedelta(days=2):
        return 'Due soon'
    return 'Upcoming'


def deadline_label(task: dict, now: datetime) -> str:
    return STATUS_BADGES[deadline_status(task, now)]


# Version 1.4: the sidebar menu has seven sections. Two sections group several pages and open on an overview.
HOME = '🏠 Home'
TIMETABLE = '🗂️ Manage Timetable'
TECHNICAL = '🛠️ Explainability'   # version 1.15: was '🛠️ Technical'
SECTION_PAGES = {
    TIMETABLE: ('✅ Task Management', '📅 Fixed Schedule', '📆 Schedule Recommendations', '🗓️ Weekly Calendar'),
    TECHNICAL: ('🧠 Priority Recommendations', '📈 Productivity Insights', '🔬 Evaluation Centre'),
}
SECTION_VIEW_KEYS = {TIMETABLE: 'timetable_view', TECHNICAL: 'technical_view'}
OVERVIEW = '📋 Overview'


def section_of(page: str) -> str:
    """The sidebar section that contains ``page`` (a section is its own section)."""
    return next((section for section, pages in SECTION_PAGES.items() if page in pages), page)


def go_to(page: str, **state) -> None:
    """Button callback: switch page (and optionally set widget state) before the next run."""
    section = section_of(page)
    st.session_state['nav'] = section
    if section != page:
        st.session_state[SECTION_VIEW_KEYS[section]] = page
    elif section in SECTION_VIEW_KEYS:
        st.session_state[SECTION_VIEW_KEYS[section]] = OVERVIEW
    st.session_state.update(state)


def missed_sessions(now: datetime, days: int = 14) -> list[dict]:
    """Saved sessions that have ended in the last ``days`` days for tasks that are still unfinished."""
    open_ids = {t['id'] for t in list_tasks() if t['status'] != 'Completed'}
    since = now - timedelta(days=days)
    return [b for b in list_study_blocks() if b['task_id'] in open_ids and not b.get('completed_at')
            and since <= datetime.fromisoformat(b['end_at']) <= now]


def clear_ticks(key: str) -> None:
    # A new table key clears the ticks: the old row numbers would otherwise select the rows that moved up.
    st.session_state[f'{key}_round'] = st.session_state.get(f'{key}_round', 0) + 1


def complete_selected(ids: list[int], key: str, container=None) -> None:
    """Version 1.4: tick rows in a task table, then one click marks them all completed."""
    if (container or st).button(f'✓ Mark {len(ids)} selected task(s) completed' if ids
                                else '✓ Mark selected tasks completed',
                                disabled=not ids, key=f'{key}_complete', type='primary' if ids else 'secondary'):
        now = local_now()
        for tid in ids:
            set_task_status(tid, 'Completed', now=now)
        clear_ticks(key)
        flash_success(f'{len(ids)} task(s) marked as completed. Their planned academic tasks were released.')


def selectable_table(rows: list[dict], key: str) -> list[int]:
    """Table whose rows can be ticked (row selection); returns the IDs of the ticked rows."""
    event = st.dataframe(rows, hide_index=True, width='stretch', on_select='rerun', selection_mode='multi-row',
                         key=f"{key}_{st.session_state.get(f'{key}_round', 0)}_{abs(hash(tuple(r['ID'] for r in rows)))}")
    picked = getattr(getattr(event, 'selection', None), 'rows', None) or []
    return [rows[i]['ID'] for i in picked if 0 <= i < len(rows)]


def unfinished_ids(rows: list[dict], ids: list[int]) -> list[int]:
    return [r['ID'] for r in rows if r['ID'] in ids and r['Progress'] != 'Completed']


def plural(count: int, noun: str) -> str:
    return f'{count} {noun}' + ('' if count == 1 else 's')


@st.dialog('🗑️ Confirm delete')
def confirm_delete(ids: list[int], names: list[str], noun: str, delete, key: str) -> None:
    """Version 1.6: pop-up that asks once more before ticked items are deleted for good."""
    st.markdown(f'**Are you sure you want to delete?** The selected {plural(len(ids), noun)} will be deleted '
                'permanently.')
    st.markdown('\n'.join(f'- {name}' for name in names[:10])
                + (f'\n- … and {len(names) - 10} more' if len(names) > 10 else ''))
    yes, no = st.columns(2)
    if yes.button('🗑️ Yes, delete', type='primary', key=f'{key}_delete_yes', width='stretch'):
        try:
            count = delete(ids)
        except DATA_ERRORS as exc:
            st.error(f'Nothing was deleted: {exc}')
            return
        clear_ticks(key)
        st.session_state.pop('plan_preview', None)   # a plan preview may refer to removed items
        flash_success(f'{plural(count, noun)} deleted.')
    if no.button('Cancel', key=f'{key}_delete_no', width='stretch'):
        st.rerun()


def delete_selected(ids: list[int], names: dict[int, str], noun: str, delete, key: str, container=None) -> None:
    """Button under a tickable table; opens :func:`confirm_delete` for the ticked rows."""
    if (container or st).button(f'🗑️ Delete {len(ids)} selected {noun}(s)' if ids else f'🗑️ Delete selected {noun}s',
                                disabled=not ids, key=f'{key}_delete'):
        confirm_delete(ids, [names[i] for i in ids], noun, delete, key)


def delete_each(delete_one):
    """Delete items one by one (planned academic tasks, fixed events); returns how many were deleted."""
    def run(ids: list[int]) -> int:
        count = 0
        for item_id in ids:
            try:
                delete_one(item_id)
                count += 1
            except DATA_ERRORS:
                pass   # already removed
        return count
    return run


def session_done_button(block: dict, key: str, container=None) -> None:
    target = container or st
    if block.get('completed_at'):
        if target.button('↩ Not done', key=f'{key}_undo_{block["id"]}', help='Undo “done” for this academic task.'):
            set_block_done(block['id'], False, now=local_now())
            flash_success('Academic task marked as not done.')
    elif target.button('✓ Done', key=f'{key}_done_{block["id"]}', help='I did this academic task.'):
        set_block_done(block['id'], True, now=local_now())
        flash_success(f"{block_type(block)} for “{block['task_title']}” marked as done. Its time counts as done.")


SORT_KEYS = {'Priority (highest first)': None,
             'Deadline (soonest first)': lambda t: (t['deadline'], t['id']),
             'Recently added': lambda t: -t['id']}


def task_rows(tasks: list[dict], now: datetime, sort: str = 'Priority (highest first)') -> list[dict]:
    ranked = rank_tasks(tasks, now=now)
    if SORT_KEYS.get(sort):
        ranked.sort(key=SORT_KEYS[sort])
    return [{
        'ID': t['id'], 'Status': deadline_label(t, now), 'Task': t['title'], 'Category': t['category'],
        'Deadline (MYT)': fmt_dt(t['deadline']),
        'Priority': t['priority_level'],
        'Score / 100': t['priority_score'],
        'Duration (min)': t['estimated_minutes'],
        'Importance': t['importance'], 'Difficulty': t['difficulty'], 'Progress': t['status'],
    } for t in ranked]


def agenda_rows(items: list[dict]) -> list[dict]:
    return [{'Time': (i['start'].strftime('%I:%M %p') if i['kind'] == 'Deadline'
                      else f"{i['start']:%I:%M %p} – {i['end']:%I:%M %p}"),
             'Type': (f"{ACTIVITY_ICONS[i['activity']]} {i['activity']}" if i.get('activity') else i['kind']),
             'Item': i['title'], 'Detail': i['detail']} for i in items]


def reminder_kind(kind: str) -> str:
    """Reminders of planned time are stored as 'Study session'; shown as 'Academic task' (version 1.10)."""
    return 'Academic task' if kind == 'Study session' else kind


def pct_text(value: float | None) -> str:
    return '—' if value is None else f'{value:.1f}%'


# --------------------------------------------------------------------------- dashboard
GETTING_STARTED = dedent('''
    Use the **menu bar at the top** of every page: everything about your timetable is under **🗂️ Manage Timetable**
    (for example Manage Timetable › Task › Add task).

    1. **Add your classes** in 📅 Fixed Schedule (they can repeat weekly). StudyFlow never plans study over them.
    2. **Add tasks** in ✅ Task Management — assignments, exams, projects or personal activities — with a deadline
       and a time estimate.
    3. **See what to do first** on this Home page (the 🛠️ Explainability section explains each rank).
    4. **Plan your study time** in 📆 Schedule Recommendations (📝 do assignment, 📖 study / revise), then keep or
       edit the suggestions, and check them in 🗓️ Weekly Calendar.
    5. **Ask the assistant** in the panel on the left (it stays there on every page), e.g. “Help me plan my day”
       or “I have an exam next week”. 💬 AI Chatbot in the menu opens the full chat.
    6. **Tick off your work:** mark planned academic tasks ✓ Done and tasks completed, so StudyFlow knows what is
       left.

    Due reminders appear on Home under Progress (and in 🔔 Reminder Centre) while the app is open. Your study hours
    and days are in ⚙️ Preferences & Privacy.''')


def dashboard() -> None:
    now = local_now()
    tasks = list_tasks()
    metrics = calculate_metrics(tasks, now=now)
    # Version 1.13: the system's full name at the top of Home. Version 1.14: it is the page's big title, and
    # "🏠 Home" under it is a smaller section heading.
    st.markdown(f"<h1 class='home-heading'>{HOME_HEADING}</h1>", unsafe_allow_html=True)
    with st.container(key='home_title'):
        st.title('🏠 Home')
    st.caption(f'{now:%A, %d %B %Y · %I:%M %p} · Time zone: {TIME_ZONE}')
    first_visit = not st.session_state.get('seen_getting_started')
    with st.expander('👋 Getting started — how to use StudyFlow AI', expanded=first_visit and not tasks):
        st.markdown(GETTING_STARTED)
    st.session_state['seen_getting_started'] = True

    # Version 1.12: the quick actions (Add task, Plan study, Add class, My week) are in the menu bar's drop-downs,
    # and the assistant is in the left panel. Today's schedule with Progress and the reminders beside it; "My tasks"
    # uses the full page width underneath.
    sched, prog = st.columns([2.1, 1], gap='medium')
    with sched:
        head, toggle = st.columns([3, 2], vertical_alignment='bottom')
        head.subheader("📌 Today's schedule")
        view = toggle.segmented_control('Show today as', ['📊 Chart', '📋 List'], default='📊 Chart',
                                        key='today_view', label_visibility='collapsed')
        if view == '📋 List':
            today_items = day_agenda(calendar_items(start=now.date(), days=1, now=now), now.date())
            if today_items:
                show_table(agenda_rows(today_items))
            else:
                st.caption('Nothing scheduled today.')
        else:   # version 1.9: today as a timeline chart (the default)
            show_day_chart(now.date(), now, key='home_day_chart', title="Today's schedule")
    with prog:
        home_progress(tasks, metrics, now)
        home_reminders(now)
    home_today_actions(tasks, now)
    st.subheader('✅ My tasks — what to work on first')
    active_ranked = [t for t in rank_tasks(tasks, now=now) if t['status'] != 'Completed']
    if not active_ranked:
        st.info('Add an academic task to receive a recommended priority.')
    else:
        top = active_ranked[0]
        st.info(f"**Recommended first: {top['title']}** · {top['priority_level']} priority "
                f"({top['priority_score']:.1f}/100). {top['priority_reason']}")
        rows = [{k: r[k] for k in ('ID', 'Status', 'Task', 'Category', 'Deadline (MYT)', 'Priority', 'Score / 100',
                                   'Duration (min)', 'Progress')} for r in task_rows(active_ranked[:8], now)]
        complete_selected(unfinished_ids(rows, selectable_table(rows, 'dash_tasks')), 'dash_tasks')
        st.caption(STATUS_LEGEND + ' · Tick a row, then press the button to mark it completed. Full list in '
                   'Task Management; scoring explained in Priority Recommendations.')
    st.divider()
    upcoming = [b for b in list_study_blocks() if datetime.fromisoformat(b['end_at']) >= now]
    st.caption(f'{len(upcoming)} upcoming academic task(s) planned. Reminders appear while the app is open '
               'or refreshed; operating-system push notifications are outside the prototype scope.')


def home_progress(tasks: list[dict], metrics: dict, now: datetime) -> None:
    """Version 1.11: progress, the due counts and the tasks behind them, beside today's schedule."""
    st.subheader('📈 Progress')
    if metrics['total']:
        st.progress(metrics['completed'] / metrics['total'],
                    text=f"{metrics['completed']} of {metrics['total']} task(s) completed")
    # Small count tiles whose labels wrap (st.metric cuts long labels short in this narrow column)
    tiles = [('Open', metrics['active'], '#1E293B'), ('Due in 7 days', metrics['due_next_7_days'], '#1E293B'),
             ('Overdue', metrics['overdue'], '#DC2626' if metrics['overdue'] else '#1E293B')]
    for col, (label, value, ink) in zip(st.columns(3, gap='small'), tiles):
        col.markdown(f"<div class='home-count' style='text-align:center;border:1px solid #E2E8F0;"
                     f"border-radius:8px;padding:6px 2px'><div style='font-size:1.6rem;font-weight:700;"
                     f"color:{ink};line-height:1.2'>{value}</div><div style='font-size:0.78rem;color:#475569;"
                     f"line-height:1.15'>{label}</div></div>", unsafe_allow_html=True)
    if metrics['overdue']:
        st.warning(f"🔴 {metrics['overdue']} overdue task(s) need attention.")
    # Version 1.9: name the tasks behind the counts, soonest first
    soon = due_soon(tasks, now=now)
    if soon['overdue'] or soon['next_days']:
        with st.container(border=True, key='due_soon_list'):
            st.markdown('**⏰ Coming up**')
            lines = [f"🔴 **{t['title']}** — {when_due(t, now)} (overdue)" for t in soon['overdue'][:3]]
            lines += [f"{deadline_label(t, now).split()[0]} **{t['title']}** — {when_due(t, now)}"
                      for t in soon['next_days'][:7]]
            st.markdown('\n'.join('- ' + line for line in lines))
            hidden = max(0, len(soon['overdue']) - 3) + max(0, len(soon['next_days']) - 7)
            if hidden:
                st.caption(f'… and {hidden} more in Task Management.')
    else:
        st.caption('Nothing is due in the next 7 days.')


def home_today_actions(tasks: list[dict], now: datetime) -> None:
    """Tick off today's academic tasks, today's suggestions and missed work (versions 1.4–1.10)."""
    today_blocks = [b for b in list_study_blocks() if datetime.fromisoformat(b['start_at']).date() == now.date()
                    and b['status'] != 'Completed']
    started = [b for b in today_blocks if datetime.fromisoformat(b['start_at']) <= now]
    if started:   # version 1.4: tick off sessions without leaving the dashboard
        st.caption('Finished a planned academic task? Mark it done so its time counts as done.')
        for blk in started[-4:]:
            text_col, button_col = st.columns([3, 1], vertical_alignment='center')
            state = '✅ ' if blk.get('completed_at') else ''
            text_col.write(f"{state}{block_type(blk)}: {blk['task_title']} · "
                           f"{datetime.fromisoformat(blk['start_at']):%I:%M %p}–"
                           f"{datetime.fromisoformat(blk['end_at']):%I:%M %p}")
            session_done_button(blk, 'dash', button_col)
    if not today_blocks and any(t['status'] != 'Completed' for t in tasks):
        # Version 1.4: suggest today's academic tasks right here, one click to save them.
        try:
            suggested = [b for b in schedule_preview(now=now)['blocks']
                         if datetime.fromisoformat(b['start_at']).date() == now.date()]
        except DATA_ERRORS:
            suggested = []
        if suggested:
            with st.container(border=True):
                st.markdown("**💡 Suggested academic tasks for today** (not saved yet)")
                show_table([{'Type': block_type(b), 'Task': b['task_title'],
                             'Time': f"{datetime.fromisoformat(b['start_at']):%I:%M %p}"
                             f" – {datetime.fromisoformat(b['end_at']):%I:%M %p}",
                             'Priority': b['priority_level']} for b in suggested])
                if st.button("💾 Save today's suggestions", type='primary', key='dash_save_today'):
                    try:
                        count = save_study_blocks([{k: b[k] for k in ('task_id', 'start_at', 'end_at')}
                                                   for b in suggested], now=local_now(),
                                                  proposed_count=len(suggested), edited_count=0)
                    except DATA_ERRORS as exc:
                        st.error(f'Could not save: {exc}')
                    else:
                        flash_success(f'Saved {count} academic task(s) for today. You will get a reminder '
                                      'before each one.')
        else:
            st.caption('No spare time is left today. Use “Plan study” to plan the coming days.')
    missed = missed_sessions(now)
    if missed:
        st.warning(f'{len(missed)} planned academic task(s) in the last two weeks have passed without being marked '
                   'done. If you did them, mark them done in Schedule Recommendations; otherwise re-plan '
                   'the missed time.')
        st.button('🔁 Re-plan missed work', key='dash_replan', on_click=go_to,
                  args=('📆 Schedule Recommendations',), kwargs={'replan_request': True})


HOME_EXAMPLES = ('Help me plan my day', 'What is due this week?')     # version 1.13: two suggestions


def chat_exchanges(messages: list[dict], limit: int = 4) -> list[list[dict]]:
    """The last ``limit`` question-and-answer exchanges, newest first (each exchange in its own order)."""
    groups: list[list[dict]] = []
    for item in messages:
        if item['role'] == 'user' or not groups:
            groups.append([])
        groups[-1].append(item)
    return groups[::-1][:limit]


def sidebar_chat(page: str) -> None:
    """Version 1.12: the left panel holds only the assistant, on every page (version 1.11 had it on Home). Answers
    appear in the panel; the conversation is the same one as on 💬 AI Chatbot, so it can be continued there."""
    st.header('💬 StudyFlow assistant')
    if page == '💬 AI Chatbot':
        st.caption('The full chat is open on this page.')
        return
    # Version 1.13: the question box at the top, two suggestions under it, and the answers at the bottom (newest
    # exchange first, so the latest answer is right under the suggestions).
    messages = st.session_state.setdefault('chat_messages', [])
    pending = st.session_state.get('chat_pending_action')
    waiting = bool(pending) and pending['action'] != 'save_blocks'
    typed = ''
    sent = False
    if waiting:
        st.caption('Confirm or cancel the change below before asking something else.')
    else:
        with st.form('side_ask', clear_on_submit=True, border=False):
            typed = st.text_input('Question', key='side_question', label_visibility='collapsed', max_chars=1000,
                                  placeholder='e.g. Help me plan my day')
            sent = st.form_submit_button('Ask', width='stretch', type='primary')
    follow = st.session_state.get('chat_follow_ups') or []
    picked = None
    if not messages:
        st.caption('Try:')
        picked = chat_quick_buttons(HOME_EXAMPLES, 'side_quick', columns=1)
    elif follow and not waiting:
        st.caption('Ask next:')
        picked = chat_quick_buttons(follow[:2], 'side_follow', columns=1)
    chat_pending_controls('side')
    # No auto-scroll: the newest exchange is at the top of this box, so it should stay scrolled to the top
    with st.container(height=380, border=True, key='side_chat_history', autoscroll=False):
        if messages:
            for exchange in chat_exchanges(messages):
                for item in exchange:
                    with st.chat_message(item['role']):
                        st.markdown(item['content'])
        else:
            st.caption('Answers appear here. Ask about your deadlines, free time or plan, or change things by '
                       'chatting, e.g. “I have an exam next Monday 9am” (changes are always confirmed first).')
    question = picked or ((typed or '').strip() if sent else '')
    if question:
        with st.spinner('Thinking…'):
            ask_chat(question[:1000])
        st.rerun()
    left, right = st.columns(2)
    left.button('Open full chat →', key='side_open_chat', width='stretch', on_click=go_to, args=('💬 AI Chatbot',))
    if messages and right.button('Clear', key='side_chat_clear', width='stretch'):
        clear_chat()
        st.rerun()


def home_reminders(now: datetime) -> None:
    """Version 1.11: due reminders on Home, each with Acknowledge, Snooze and Dismiss."""
    st.subheader('🔔 Reminders')
    config = get_reminder_settings()
    reminders_due = due_reminders(now=now)
    if not config['enabled']:
        st.info('Reminders are disabled in Study Preferences.')
    elif is_quiet_hour(now, config):
        st.info('Quiet hours are active; due reminders are held until they end.')
    elif reminders_due:
        st.caption(f'{len(reminders_due)} reminder(s) due now.')
        for item in reminders_due[:3]:
            reminder_card(item, 'home', compact=True)
        if len(reminders_due) > 3:
            st.button(f'See all {len(reminders_due)} in the Reminder Centre →', key='home_all_reminders',
                      on_click=go_to, args=('🔔 Reminder Centre',))
    else:
        st.success('No reminders are currently due.')


# ---------------------------------------------------------------------- task management
TASK_VIEWS = ('➕ Add task', '📋 View and manage tasks')
EVENT_VIEWS = ('➕ Add fixed event', '📆 View and manage')
DUE_FILTERS = ('Any time', 'Overdue', 'Today', 'Next 7 days', 'Later than 7 days')


def due_matches(task: dict, choice: str, now: datetime) -> bool:
    due = datetime.fromisoformat(task['deadline'])
    return {'Any time': True,
            'Overdue': due < now and task['status'] != 'Completed',
            'Today': due.date() == now.date(),
            'Next 7 days': now <= due <= now + timedelta(days=7),
            'Later than 7 days': due > now + timedelta(days=7)}[choice]


def task_management() -> None:
    st.title('✅ Task management')
    st.caption('Create, edit, complete and delete assignments, exams, projects, study tasks and personal '
               'activities (FR1). Fields marked * are required.')
    if view_switch('task_view', TASK_VIEWS) == 0:
        with st.form('new_task', clear_on_submit=True):
            title = st.text_input('Task title *', placeholder='e.g. Software Engineering assignment')
            description = st.text_area('Description (optional, stays on this computer)', height=85)
            col1, col2 = st.columns(2)
            with col1:
                category = st.selectbox('Category', CATEGORIES,
                                        help='Personal is for non-academic activities such as a part-time shift.')
                due_date = st.date_input('Deadline date *', value=local_now().date() + timedelta(days=2))
                importance = st.slider('Importance (1 = low, 5 = high)', 1, 5, 3,
                                       help='How much this task matters to you, e.g. its weight in the grade.')
            with col2:
                due_time = st.time_input('Deadline time (MYT)', value=time(23, 0))
                duration = st.number_input('Estimated duration (minutes)', min_value=15, max_value=1440,
                                           value=60, step=15, help='Total study time you expect: 15 to 1,440 '
                                                                   'minutes. Long tasks are split into blocks.')
                difficulty = st.slider('Difficulty (1 = easy, 5 = hard)', 1, 5, 3)
            override = st.checkbox('Save anyway if the deadline has passed or the same task is already due that day')
            if st.form_submit_button('Save task', type='primary'):
                deadline = join_datetime(due_date, due_time)
                same = find_duplicates(title, deadline) if title.strip() else []
                if deadline <= local_now() and not override:
                    st.error(f'The deadline {fmt_dt(deadline)} has already passed. Check the date, or tick '
                             '“Save anyway” to record it as an overdue task. Nothing was saved.')
                elif same and not override:
                    st.error(f"You already have task #{same[0]['id']} “{same[0]['title']}” due "
                             f"{fmt_dt(same[0]['deadline'])}. Nothing was saved, so you do not get a duplicate. "
                             'Tick “Save anyway” if this is a different task.')
                else:
                    try:
                        create_task(title=title, description=description, category=category, deadline=deadline,
                                    estimated_minutes=int(duration), importance=importance,
                                    difficulty=difficulty, now=local_now())
                    except DATA_ERRORS as exc:
                        st.error(str(exc))
                    else:
                        flash_success('Task saved.')
    else:
        tasks = list_tasks()
        now = local_now()
        c1, c2, c3 = st.columns([2, 1, 1])
        search = c1.text_input('Search tasks', placeholder='Search by title or description')
        filter_status = c2.selectbox('Progress', ['All', *STATUSES])
        filter_due = c3.selectbox('Due', DUE_FILTERS)
        c4, c5, c6 = st.columns(3)
        filter_priority = c4.selectbox('Priority', ['All', 'High', 'Medium', 'Low'])
        filter_category = c5.selectbox('Category', ['All', *CATEGORIES])
        sort = c6.selectbox('Sort by', list(SORT_KEYS))
        ranked = rank_tasks(tasks, now=now)
        shown = [t for t in ranked if (filter_status == 'All' or t['status'] == filter_status)
                 and (filter_priority == 'All' or t['priority_level'] == filter_priority)
                 and (filter_category == 'All' or t['category'] == filter_category)
                 and due_matches(t, filter_due, now)
                 and search.lower() in (t['title'] + ' ' + t['description']).lower()]
        if not shown:
            st.info('No tasks match your search or filters. Change a filter or add a task.')
            return
        rows = task_rows(shown, now, sort)
        ticked = selectable_table(rows, 'task_table')
        done_col, delete_col = st.columns(2)
        complete_selected(unfinished_ids(rows, ticked), 'task_table', container=done_col)
        delete_selected(ticked, {t['id']: f"#{t['id']} · {t['title']}" for t in shown}, 'task',
                        lambda ids: delete_tasks(ids, now=local_now()), 'task_table', container=delete_col)
        st.caption(f'{len(shown)} of {len(tasks)} task(s) shown · ' + STATUS_LEGEND
                   + ' · Tick the boxes in front of rows to mark several tasks completed or delete them at once.')
        choices = {f"#{t['id']} · {t['title']}": t['id'] for t in shown}
        selected_id = choices[st.selectbox('Choose a task to edit', list(choices))]
        task = get_task(selected_id)
        if task is None:
            return
        due = datetime.fromisoformat(task['deadline'])
        with st.form(f'edit_task_{selected_id}'):
            new_title = st.text_input('Edit title', value=task['title'])
            new_desc = st.text_area('Edit description', value=task['description'], height=75)
            c1, c2 = st.columns(2)
            with c1:
                new_category = st.selectbox('Edit category', CATEGORIES, index=CATEGORIES.index(task['category']))
                new_date = st.date_input('Edit deadline date', value=due.date())
                new_importance = st.slider('Edit importance', 1, 5, value=task['importance'])
            with c2:
                new_time = st.time_input('Edit deadline time', value=due.time())
                new_duration = st.number_input('Edit duration (minutes)', min_value=15, max_value=1440,
                                               value=task['estimated_minutes'], step=15)
                new_difficulty = st.slider('Edit difficulty', 1, 5, value=task['difficulty'])
            new_status = st.selectbox('Task status', STATUSES, index=STATUSES.index(task['status']))
            release = st.checkbox('Remove planned academic tasks that no longer fit', key=f'release_{selected_id}',
                                  help='Needed when an earlier deadline or a shorter estimate leaves saved '
                                       'academic tasks after the deadline or more planned time than the estimate.')
            if st.form_submit_button('Save changes', type='primary'):
                try:
                    removed = update_task(selected_id, title=new_title, description=new_desc,
                                          category=new_category, deadline=join_datetime(new_date, new_time),
                                          estimated_minutes=int(new_duration), importance=new_importance,
                                          difficulty=new_difficulty, status=new_status, now=local_now(),
                                          release_conflicting_blocks=release)
                except DATA_ERRORS as exc:
                    st.error(str(exc))
                else:
                    flash_success('Task updated.' + (f' {removed} planned academic task(s) that no longer fit were '
                                                     'removed; generate a new plan if you need more time.'
                                                     if removed else ''))
        if task['status'] != 'Completed' and st.button('✓ Mark completed', key=f'done_{selected_id}'):
            set_task_status(selected_id, 'Completed', now=local_now())
            flash_success('Task marked as completed. Its future planned academic tasks were released.')


# --------------------------------------------------------------------- prioritisation
def priority_recommendations() -> None:
    now = local_now()
    st.title('🧠 Intelligent task prioritisation')
    st.caption('Explainable weighted scoring of urgency, importance, nearby deadlines, difficulty and duration (FR2).')
    ranked = [task for task in rank_tasks(list_tasks(), now=now) if task['status'] != 'Completed']
    if not ranked:
        st.info('No active tasks to rank. Add a task in Task Management to begin.')
        return
    col1, col2, col3 = st.columns(3)
    col1.metric('High priority', sum(t['priority_level'] == 'High' for t in ranked))
    col2.metric('Medium priority', sum(t['priority_level'] == 'Medium' for t in ranked))
    col3.metric('Low priority', sum(t['priority_level'] == 'Low' for t in ranked))
    st.subheader('Ranked active tasks')
    show_table(task_rows(ranked, now))

    lookup = {f"#{t['id']} · {t['title']}": t for t in ranked}
    task = lookup[st.selectbox('Select a task to see why it is ranked here', list(lookup))]
    st.subheader('Explainable priority breakdown')
    c1, c2 = st.columns([1, 2])
    with c1:
        st.metric('Recommended priority', task['priority_level'])
        st.metric('Weighted score', f"{task['priority_score']:.1f} / 100")
    with c2:
        st.write(task['priority_reason'])
        st.caption('Importance and difficulty are your inputs. Urgency and nearby-deadline workload are '
                   'derived from the current task list and update automatically.')
    label_map = {'urgency': 'Deadline urgency', 'importance': 'User importance',
                 'deadline_congestion': 'Nearby deadlines (workload)', 'difficulty': 'Difficulty',
                 'time_required': 'Estimated time (small penalty)'}
    breakdown = pd.DataFrame([{'Factor': label_map[key], 'Factor / 100': task['priority_factors'][key],
                               'Weight': WEIGHTS[key],
                               'Contribution': task['priority_contributions'][key]} for key in WEIGHTS])
    chart = alt.Chart(breakdown).mark_bar(cornerRadius=3).encode(
        x=alt.X('Contribution:Q', title='Contribution to score (points)'),
        y=alt.Y('Factor:N', sort='-x', title=None),
        color=alt.condition(alt.datum.Contribution < 0, alt.value('#DC2626'), alt.value('#2563EB')),
        tooltip=['Factor', 'Factor / 100', 'Weight', 'Contribution']).properties(height=200)
    st.altair_chart(chart, width='stretch')
    show_table(breakdown.assign(Weight=breakdown['Weight'].map(lambda w: f'{w:+.0%}')))
    st.caption(f'High ≥ {HIGH_THRESHOLD:.0f}; Medium ≥ {MEDIUM_THRESHOLD:.0f}; Low below '
               f'{MEDIUM_THRESHOLD:.0f}. Scores are suggestions; you decide what to do.')
    with st.expander('How does the ranking model work?'):
        st.markdown(dedent('''
        **Priority score** = 0.55 × urgency + 0.25 × importance + 0.12 × nearby-deadline workload
        + 0.08 × difficulty − 0.02 × estimated-time factor (each factor normalised to 0–100).

        Urgency is 100 within 24 hours of the deadline and decreases to 0 at 30 days. Nearby-deadline
        workload counts other unfinished tasks due within ±48 hours (capped at five). The duration
        penalty is deliberately small so long, important tasks are not pushed down.

        **Limitations:** the weights are documented design values from the proposal (Equation 1),
        not weights learned from data. The ranking does not predict grades or completion time.'''))


# ---------------------------------------------------------------------- scheduling
def make_plan(tasks, preferences, now, *, days: int, block_max: int, strategy: str, reason: str = '') -> None:
    with st.spinner('Finding free study time around your classes and deadlines…'):
        try:
            proposal = generate_schedule(tasks=tasks, events=list_events(), preferences=preferences,
                                         existing_blocks=list_study_blocks(), now=now, days=days,
                                         max_block_minutes=block_max, strategy=strategy)
        except DATA_ERRORS as exc:
            st.error(str(exc))
            return
    detail = {'proposed_blocks': len(proposal['blocks']), 'horizon_days': days,
              'allocation_percent': proposal['allocation_percent'], 'strategy': proposal['strategy'],
              'unscheduled_tasks': len(proposal['unscheduled'])}
    if reason:
        detail['reason'] = reason
    record_activity('schedule_generated', occurred_at=now, detail=detail)
    st.session_state['plan_preview'] = proposal
    st.session_state['plan_preview_version'] = st.session_state.get('plan_preview_version', 0) + 1
    st.rerun()


def schedule_recommendations() -> None:
    now = local_now()
    st.title('📆 Personalised schedule recommendations')
    st.caption('Priority-aware, constraint-based study planning (FR4). Suggestions stay under your control.')
    tasks = list_tasks()
    if not [t for t in tasks if t['status'] != 'Completed']:
        st.info('First add an unfinished task in Task Management.')
        return
    preferences = get_preferences()
    days_text = ', '.join(WEEKDAY_NAMES[int(c)] for c in preferences.get('study_days') or '0123456')
    limit = daily_limit(preferences)
    st.write(f"**Study hours:** {preferences['study_start']}–{preferences['study_end']} on {days_text} · "
             f"**Break:** {preferences['break_minutes']} min · **Gap around classes:** "
             f"{event_gap(preferences)} min · **Daily limit:** "
             + (f'{limit / 60:g} h of study per day' if limit else 'none')
             + ' · fixed events (with the gap before and after) and saved academic tasks are treated as busy.')
    missed = missed_sessions(now)
    if missed:
        with st.container(border=True):
            st.warning(f'**{len(missed)} missed or past academic task(s)** for unfinished tasks that were not marked '
                       'done. If you did them, press **✓ Done** below so the time counts. Otherwise a new plan '
                       'places the remaining time in your next free slots before each deadline.')
            for blk in missed[:6]:
                text_col, button_col = st.columns([4, 1], vertical_alignment='center')
                text_col.write(f"{block_type(blk)}: {blk['task_title']} · was planned {fmt_dt(blk['start_at'])}")
                session_done_button(blk, 'missed', button_col)
            replan = st.button('🔁 Re-plan missed work', type='primary', key='replan_missed')
    else:
        replan = False
    if replan or st.session_state.pop('replan_request', False):
        make_plan(tasks, preferences, now, days=7, block_max=DEFAULT_BLOCK_MINUTES, strategy='auto',
                  reason='replan_missed')
    with st.form('generate_study_plan'):
        c1, c2, c3 = st.columns(3)
        days = c1.slider('Planning horizon (days)', 1, 14, 7)
        block_max = c2.slider('Maximum continuous block (minutes)', 15, 240, DEFAULT_BLOCK_MINUTES, step=15)
        strategy_label = c3.selectbox('Planning strategy', ['Auto (recommended)', 'Priority-first',
                                                            'Earliest-deadline-first'])
        if st.form_submit_button('Generate suggested schedule', type='primary'):
            strategy = {'Auto (recommended)': 'auto', 'Priority-first': 'priority',
                        'Earliest-deadline-first': 'deadline'}[strategy_label]
            make_plan(tasks, preferences, now, days=days, block_max=block_max, strategy=strategy)
    preview = st.session_state.get('plan_preview')
    if preview:
        st.subheader('Suggested academic tasks — review before saving')
        a, b, c, d = st.columns(4)
        a.metric('Suggested', len(preview['blocks']))
        b.metric('Allocated time', f"{preview['allocated_minutes']} min")
        c.metric('Outstanding time covered', f"{preview['allocation_percent']:.1f}%")
        d.metric('Strategy used', preview['strategy_label'])
        if preview['strategy_requested'] == 'auto' and len(preview['alternatives']) > 1:
            alt_rows = [{'Strategy': name.title(), 'Allocated (min)': v['allocated_minutes'],
                         'Unscheduled (min)': v['unscheduled_minutes']} for name, v in preview['alternatives'].items()]
            st.caption('Auto mode compared both orderings and kept the one that fits more work before deadlines:')
            show_table(alt_rows)
        if preview['blocks']:
            st.warning('⚠️ **These academic tasks are not saved yet.** Press **Save selected academic tasks** below to add '
                       'them to your calendar and get reminders.')
            st.write('Each suggestion says what it is for: **📝 Do assignment** (assignments, reports, projects) or '
                     '**📖 Study / revise** (exams, quizzes, reading). '
                     'Change **Start / End** with the date-time picker or untick **Include** to reject one. '
                     'Every selected one is re-checked before saving.')
            editable = pd.DataFrame([{'Include': True, 'Type': block_type(blk), 'Task': blk['task_title'],
                                      'Priority': f"{blk['priority_level']} ({blk['priority_score']:.1f})",
                                      'Start (MYT)': datetime.fromisoformat(blk['start_at']),
                                      'End (MYT)': datetime.fromisoformat(blk['end_at']),
                                      'Minutes': blk['duration_minutes']} for blk in preview['blocks']])
            picker = {'format': 'ddd D MMM YYYY, HH:mm', 'step': 900}
            edited = st.data_editor(editable, hide_index=True, width='stretch', num_rows='fixed',
                                    disabled=['Type', 'Task', 'Priority', 'Minutes'],
                                    column_config={'Start (MYT)': st.column_config.DatetimeColumn('Start (MYT)', **picker),
                                                   'End (MYT)': st.column_config.DatetimeColumn('End (MYT)', **picker)},
                                    key=f"plan_editor_{st.session_state.get('plan_preview_version', 0)}")
            if st.button('Save selected academic tasks', type='primary'):
                chosen, edited_count = [], 0
                for idx, row in enumerate(edited.to_dict(orient='records')):
                    if not row['Include']:
                        continue
                    item = preview['blocks'][idx]
                    start, end = iso_minutes(row['Start (MYT)']), iso_minutes(row['End (MYT)'])
                    edited_count += (start != item['start_at'] or end != item['end_at'])
                    chosen.append({'task_id': item['task_id'], 'start_at': start, 'end_at': end})
                try:
                    count = save_study_blocks(chosen, now=local_now(), proposed_count=len(preview['blocks']),
                                              edited_count=edited_count)
                except DATA_ERRORS as exc:
                    st.error(f'Unable to save plan: {exc}')
                    st.info('If the preview is old, generate a new plan. If a conflict exists, adjust the times.')
                else:
                    st.session_state.pop('plan_preview', None)
                    flash_success(f'Saved {count} academic task(s).')
        else:
            st.info('No more academic tasks could be suggested. Tasks may be fully planned, overdue, '
                    'or outside your available hours.')
        if preview['unscheduled']:
            st.warning('Some study time could not be allocated before deadlines or within the horizon.')
            show_table([{'Task': x['title'], 'Minutes not planned': x['remaining_minutes'],
                         'Explanation': x['reason']} for x in preview['unscheduled']])
        if st.button('Discard proposal'):
            st.session_state.pop('plan_preview', None)
            st.rerun()
    st.divider()
    st.subheader('Saved academic tasks')
    blocks = list_study_blocks()
    open_ids = {t['id'] for t in tasks if t['status'] != 'Completed'}
    if not blocks:
        st.info('No academic tasks saved yet. Generate a recommendation and accept the ones you want.')
    else:
        studied = done_minutes(blocks)
        ticked = selectable_table([{'ID': blk['id'], 'Type': block_type(blk), 'Task': blk['task_title'],
                                    'Start (MYT)': fmt_dt(blk['start_at']),
                                    'End (MYT)': fmt_dt(blk['end_at']),
                                    'Status': ('✅ Done' if blk.get('completed_at') else
                                               'Upcoming' if datetime.fromisoformat(blk['end_at']) > now else
                                               'Past · task done' if blk['task_id'] not in open_ids
                                               else 'Missed or past')}
                                   for blk in blocks], 'block_table')
        delete_selected(ticked, {blk['id']: f"#{blk['id']} · {blk['task_title']} · {fmt_dt(blk['start_at'])}"
                                 for blk in blocks}, 'academic task',
                        delete_each(lambda bid: delete_study_block(bid, now=local_now())), 'block_table')
        st.caption('Tick the boxes in front of rows to delete several saved academic tasks at once.')
        if studied:
            st.caption('Done so far (academic tasks marked done): ' + ', '.join(
                f"{next(b['task_title'] for b in blocks if b['task_id'] == tid)} {mins} min"
                for tid, mins in studied.items()) + '. Done time counts towards each task’s estimate.')
        choices = {f"#{blk['id']} · {block_type(blk)}: {blk['task_title']} · {fmt_dt(blk['start_at'])}"
                   + (' · done' if blk.get('completed_at') else ''): blk for blk in blocks}
        item = choices[st.selectbox('Choose a saved academic task', list(choices), key='saved_block_choice')]
        if datetime.fromisoformat(item['start_at']) <= now or item.get('completed_at'):
            session_done_button(item, 'saved')
        a = datetime.fromisoformat(item['start_at'])
        b = datetime.fromisoformat(item['end_at'])
        with st.form(f'reschedule_{item["id"]}'):
            st.caption('Move a saved academic task. Study hours, deadline, fixed events, breaks and the task '
                       'estimate are re-checked.')
            col1, col2, col3 = st.columns(3)
            day = col1.date_input('Date', value=a.date())
            start = col2.time_input('Start', value=a.time())
            finish = col3.time_input('End', value=b.time())
            if st.form_submit_button('Save new time'):
                try:
                    reschedule_study_block(item['id'], start_at=join_datetime(day, start),
                                           end_at=join_datetime(day, finish), now=local_now())
                except DATA_ERRORS as exc:
                    st.error(str(exc))
                else:
                    st.session_state.pop('plan_preview', None)
                    flash_success('Academic task moved.')
    with st.expander('How are recommendations calculated?'):
        st.markdown(dedent('''
        1. Rank unfinished tasks with the explainable priority score.
        2. Subtract future saved study minutes from each task's estimated duration.
        3. Search 15-minute steps for the earliest free period inside your preferred study hours.
        4. Reject periods that overlap fixed events (plus the gap kept around them), saved academic tasks (plus your
           break) or pass the deadline.
        5. Split long tasks into blocks no longer than the chosen maximum.
        6. **Auto** also tries earliest-deadline-first and keeps it only if it leaves less work unscheduled.
        7. Only your chosen study days are used. A gap of your break length is kept between blocks.
        8. At most your **daily limit** (4 hours by default, set in Preferences) is planned per day, and each task
           first gets at most 2 hours a day so long tasks are spread over several days.
        9. For an exam task, the two hours after the exam time are kept free.
        10. Academic tasks you mark **✓ Done** count as done. Missed ones that are not marked done are not
            counted, so **Re-plan missed work** moves that time to the next free slots.

        11. Each suggestion is labelled **📝 Do assignment** (Assignment and Project tasks) or **📖 Study / revise**
            (Exam and Study tasks, or a title such as “quiz revision”); Personal and Other tasks are read from
            the title.

        **Limitations:** a greedy heuristic, not a globally optimal optimiser. Saved academic tasks are plans,
        not proof that work was completed.'''))


# ------------------------------------------------------------------------- calendar
def calendar_chart(items: list[dict], start: date, days: int) -> alt.Chart:
    labels = [(start + timedelta(days=i)).strftime('%a %d %b') for i in range(days)]
    rows = []
    for it in items:
        s, e = it['start'], it['end']
        start_h = s.hour + s.minute / 60
        end_h = start_h if it['kind'] == 'Deadline' else (e.hour + e.minute / 60 if e.date() == s.date() else 24.0)
        rows.append({'Day': s.strftime('%a %d %b'), 'Start': start_h, 'End': end_h, 'Kind': shown_kind(it),
                     'Title': it['title'], 'Detail': it['detail'],
                     'When': s.strftime('%I:%M %p') if it['kind'] == 'Deadline'
                     else f"{s:%I:%M %p} – {e:%I:%M %p}"})
    frame = pd.DataFrame(rows, columns=['Day', 'Start', 'End', 'Kind', 'Title', 'Detail', 'When'])
    lo = min([7.0] + [floor(r['Start']) for r in rows])
    hi = max([23.0] + [ceil(r['End']) for r in rows])
    frame['Label'] = frame['Title'].str.slice(0, 30)
    frame['Mid'] = (frame['Start'] + frame['End']) / 2
    frame['Wide'] = (frame['End'] - frame['Start']) >= 1.0   # labels are cut to the bar width (version 1.4)
    base = alt.Chart(frame).encode(
        y=alt.Y('Day:N', sort=labels, scale=alt.Scale(domain=labels), title=None),
        color=alt.Color('Kind:N', scale=alt.Scale(domain=list(KIND_COLOURS), range=list(KIND_COLOURS.values())),
                        legend=alt.Legend(orient='top', title=None)),
        tooltip=['Kind', 'Title', 'When', 'Detail'])
    x_axis = alt.X('Start:Q', scale=alt.Scale(domain=[lo, hi]), title='Hour of day (MYT)',
                   axis=alt.Axis(tickMinStep=1, values=list(range(int(lo), int(hi) + 1))))
    bars = base.transform_filter(alt.datum.Kind != 'Deadline').mark_bar(
        cornerRadius=4, opacity=0.9, height={'band': 0.8}).encode(x=x_axis, x2='End:Q')
    labels_layer = alt.Chart(frame).transform_filter(
        (alt.datum.Kind != 'Deadline') & alt.datum.Wide).mark_text(
        fontSize=11, fontWeight='bold',
        limit=alt.expr(f'max(0, (datum.End - datum.Start) / {hi - lo} * width - 8)')).encode(
        color=alt.condition(alt.datum.Kind == 'Fixed event', alt.value('#1E293B'), alt.value('white')),
        x=alt.X('Mid:Q', scale=alt.Scale(domain=[lo, hi])), y=alt.Y('Day:N', sort=labels, scale=alt.Scale(domain=labels)),
        text='Label:N', tooltip=['Kind', 'Title', 'When', 'Detail'])
    diamonds = base.transform_filter(alt.datum.Kind == 'Deadline').mark_point(
        shape='diamond', size=170, filled=True, opacity=1).encode(x=x_axis)
    return (bars + labels_layer + diamonds).properties(height=max(300, 70 * days))


# Version 1.9: one day as a timeline chart (Home page and the daily agenda of the Weekly Calendar).
# Version 1.10: academic tasks get a lane per activity; "Free to study" is now "Spare time".
LANE_COLOURS = {'Class / event': KIND_COLOURS['Fixed event'], DO_ASSIGNMENT: KIND_COLOURS[DO_ASSIGNMENT],
                STUDY_REVISE: KIND_COLOURS[STUDY_REVISE], OTHER_TASK: KIND_COLOURS[OTHER_TASK],
                SPARE_TIME: '#86EFAC', 'Deadline': KIND_COLOURS['Deadline']}
LANE_TEXT = {'Class / event': '#1E293B', DO_ASSIGNMENT: '#FFFFFF', STUDY_REVISE: '#FFFFFF', OTHER_TASK: '#FFFFFF',
             SPARE_TIME: '#14532D'}


def _fit_label(title: str, hours: float, per_hour: int = 5) -> str:
    """Shorten a bar label to what fits in a bar of that many hours (about 5 characters an hour; about 10 in the
    larger pop-up chart)."""
    room = int(hours * per_hour)
    if room < 4:
        return ''
    return title if len(title) <= room else title[:room - 1].rstrip() + '…'


PICKS = ('pick_area', 'pick_bar', 'pick_due')     # version 1.11: a click anywhere on the day chart enlarges it


def day_chart(timeline: dict, day: date, now: datetime, *, pickable: bool = False,
              title: str | None = None) -> alt.LayerChart:
    """Classes, academic tasks (by activity), spare time and deadlines of one day on a single time axis.

    ``pickable`` adds click selections (empty area, bars and labels, deadlines) so a click can open the larger view;
    ``title`` makes the larger, labelled version shown in that pop-up."""
    rows = []
    for r in timeline['rows']:
        s, e = r['start'], r['end']
        start_h = s.hour + s.minute / 60
        deadline = r['lane'] == 'Deadline'
        end_h = start_h if deadline else (e.hour + e.minute / 60 if e.date() == s.date() else 24.0)
        name = hours_text((e - s).total_seconds() // 60) if r['lane'] == SPARE_TIME else r['title']
        rows.append({'Lane': r['lane'], 'Start': start_h, 'End': end_h, 'Title': r['title'], 'Detail': r['detail'],
                     'Name': name, 'When': f'{s:%I:%M %p}' if deadline else f'{s:%I:%M %p} – {e:%I:%M %p}'})
    frame = pd.DataFrame(rows, columns=['Lane', 'Start', 'End', 'Title', 'Detail', 'Name', 'When'])
    study_start = time.fromisoformat(timeline['study_start'])
    study_end = time.fromisoformat(timeline['study_end'])
    lo = max(0, min([study_start.hour] + [floor(v) for v in frame['Start']]))
    hi = min(24, max([ceil(study_end.hour + study_end.minute / 60)]     # room after a deadline for its ◆
                     + [ceil(v + (0.4 if lane == 'Deadline' else 0)) for v, lane in zip(frame['End'], frame['Lane'])]))
    hi = max(hi, lo + 1)
    big = title is not None
    frame['Label'] = [_fit_label(t, e - s, 10 if big else 5)
                      for t, s, e in zip(frame['Name'], frame['Start'], frame['End'])]
    frame['Mid'] = (frame['Start'] + frame['End']) / 2
    present = set(frame['Lane'])     # 'Other task' only when the day has one
    lanes = [lane for lane in LANE_COLOURS if lane != OTHER_TASK or lane in present]
    y = alt.Y('Lane:N', sort=lanes, scale=alt.Scale(domain=lanes), title=None,
              axis=alt.Axis(labelFontSize=12, labelLimit=140))
    x = alt.X('Start:Q', scale=alt.Scale(domain=[lo, hi]), title='Time of day (MYT)',
              axis=alt.Axis(values=list(range(lo, hi + 1)), labelExpr=(
                  "datum.value == 0 || datum.value == 24 ? '12 AM' : datum.value == 12 ? '12 PM' : "
                  "datum.value < 12 ? datum.value + ' AM' : (datum.value - 12) + ' PM'"),
                  grid=True, gridColor='#E2E8F0'))
    tooltip = ['Lane', 'Title', 'When', 'Detail']
    colour = alt.Color('Lane:N', scale=alt.Scale(domain=lanes, range=[LANE_COLOURS[lane] for lane in lanes]),
                       legend=None)
    base = alt.Chart(frame).encode(y=y, color=colour, tooltip=tooltip)
    bars = base.transform_filter(alt.datum.Lane != 'Deadline').mark_bar(
        cornerRadius=4, height={'band': 0.7}, stroke='white', strokeWidth=2).encode(x=x, x2='End:Q')
    texts = [alt.Chart(frame).transform_filter((alt.datum.Lane == lane) & (alt.datum.Label != '')).mark_text(
        fontSize=13 if big else 11, fontWeight='bold', color=ink).encode(
        x=alt.X('Mid:Q', scale=alt.Scale(domain=[lo, hi])), y=y, text='Label:N', tooltip=tooltip)
        for lane, ink in LANE_TEXT.items()]
    diamonds = base.transform_filter(alt.datum.Lane == 'Deadline').mark_point(
        shape='diamond', size=260 if big else 190, filled=True, opacity=1).encode(x=x)
    if pickable:
        # Clicks on a bar or its label, on a deadline, or on an empty part of the plot all count.
        area = alt.Chart(pd.DataFrame({'Start': [lo], 'End': [hi]})).mark_rect(fill='transparent').encode(
            x=alt.X('Start:Q', scale=alt.Scale(domain=[lo, hi])), x2='End:Q').add_params(
            alt.selection_point(name='pick_area', on='click', clear=False))
        bars = bars.add_params(alt.selection_point(name='pick_bar', on='click', clear=False))
        texts = [t.add_params(alt.selection_point(name=f'pick_text_{i}', on='click', clear=False))
                 for i, t in enumerate(texts)]
        diamonds = diamonds.add_params(alt.selection_point(name='pick_due', on='click', clear=False))
        layers = [area, bars, *texts, diamonds]
    else:
        layers = [bars, *texts, diamonds]
    now_h = now.hour + now.minute / 60
    if day == now.date() and lo <= now_h <= hi:
        # Version 1.10: the current time is an orange badge above the chart (it covers nothing) with a line drawn
        # behind the bars, so it shows in the gaps without hiding a bar or its label.
        marker = pd.DataFrame({'Start': [now_h], 'Text': [f'▼ Now {now:%I:%M %p}']})
        at = alt.X('Start:Q', scale=alt.Scale(domain=[lo, hi]))
        align = 'left' if now_h - lo < (hi - lo) * 0.12 else 'right' if hi - now_h < (hi - lo) * 0.12 else 'center'
        nudge = {'left': -5, 'center': 0, 'right': 5}[align]
        layers.insert(1 if pickable else 0,
                      alt.Chart(marker).mark_rule(color=NOW_COLOUR, size=2.5, opacity=0.9).encode(x=at))
        layers.append(alt.Chart(marker).mark_text(
            align=align, baseline='bottom', dx=nudge, dy=-4, fontSize=13, fontWeight='bold', color=NOW_COLOUR
        ).encode(x=at, y=alt.value(0), text='Text:N'))
    chart = alt.layer(*layers).properties(height=(62 if big else 40) * len(lanes) + 95,
                                          padding={'top': 26, 'left': 5, 'right': 12, 'bottom': 5})
    if big:
        chart = chart.properties(title=alt.TitleParams(title, anchor='start', fontSize=18, offset=34))
    return chart


def pick_names() -> list[str]:
    """All click selections of a pickable day chart (one per text layer as well)."""
    return [*PICKS, *(f'pick_text_{i}' for i in range(len(LANE_TEXT)))]


def enlarge_day_chart(timeline: dict, day: date, now: datetime, title: str) -> None:
    """Version 1.11: a larger copy of the day chart in a pop-up, labelled with what it shows."""
    def body() -> None:
        st.altair_chart(day_chart(timeline, day, now, title=f'📌 {title} · {day:%A %d %B %Y}'), width='stretch')
        st.caption(day_summary(timeline, day, now))
    # Closing the pop-up reruns the page, so the chart under it is drawn afresh and can be clicked again.
    st.dialog(f'📌 {title}', width='large', on_dismiss='rerun')(body)()


def show_day_chart(day: date, now: datetime, *, key: str, title: str | None = None) -> None:
    """The day chart with a one-line summary under it (version 1.9). Version 1.11: clicking the chart opens a
    larger, labelled copy in a pop-up (the selection is reset each time so the pop-up opens once per click)."""
    timeline = day_timeline(day=day, now=now)
    if not timeline['rows']:
        st.caption(f'Nothing on {day:%A %d %B} and no spare time left within your study hours.')
        return
    title = title or ("Today's schedule" if day == now.date() else f'Schedule for {day:%a %d %b}')
    round_key = f'{key}_round'
    names = pick_names()
    event = st.altair_chart(day_chart(timeline, day, now, pickable=True), width='stretch',
                            key=f'{key}_{st.session_state.get(round_key, 0)}', on_select='rerun',
                            selection_mode=names)
    if any((event.selection or {}).get(name) for name in names):
        st.session_state[round_key] = st.session_state.get(round_key, 0) + 1
        enlarge_day_chart(timeline, day, now, title)
    st.caption(day_summary(timeline, day, now) + ' 🔍 Click the chart to see it larger.')


def day_summary(timeline: dict, day: date, now: datetime) -> str:
    counts = {lane: sum(r['lane'] == lane for r in timeline['rows']) for lane in LANE_COLOURS}
    free, opened = timeline['free_minutes'], timeline['open_minutes']
    left = hours_text(free) if free else 'none'
    if free < opened:
        left += f' (your daily study limit; the spare time adds up to {hours_text(opened)})'
    planned = ' · '.join(f'{counts[k]} {k.lower()}' for k in (DO_ASSIGNMENT, STUDY_REVISE, OTHER_TASK) if counts[k])
    return (f"{counts['Class / event']} class(es) or event(s) · " + (planned or 'no academic tasks planned')
            + f" · {counts['Deadline']} deadline(s) · study time left: {left}."
            + (' The orange line represents the current time.' if day == now.date() else '')
            + ' Green is spare time (the gap around classes is left out). Hover for details.')


def hours_text(minutes: int) -> str:
    """95 -> '1 h 35 min', 120 -> '2 h', 45 -> '45 min'."""
    h, m = divmod(int(minutes), 60)
    return ' '.join(part for part in (f'{h} h' if h else '', f'{m} min' if m else '') if part) or '0 min'


def when_due(task: dict, now: datetime) -> str:
    """'Thu 10 Dec, 05:00 PM · in 2 days' (version 1.9)."""
    due = datetime.fromisoformat(task['deadline'])
    days = (due.date() - now.date()).days
    rel = ('today' if days == 0 else 'tomorrow' if days == 1 else f'in {days} days' if days > 1
           else 'yesterday' if days == -1 else f'{-days} days ago')
    return f'{due:%a %d %b, %I:%M %p} · {rel}'


def weekly_calendar() -> None:
    now = local_now()
    st.title('🗓️ Weekly calendar')
    st.caption('Classes and commitments, saved academic tasks (📝 do assignment, 📖 study / revise) and deadlines '
               'in one view (FR6).')
    # Version 1.4: a rolling 7-day view that starts today (so on a Sunday the coming week is visible),
    # moved 7 days at a time.
    offset = st.session_state.get('calendar_week_offset', 0)
    c1, c2, c3, c4 = st.columns([1, 1, 2, 1])
    if c1.button('◀ Previous 7 days'):
        st.session_state['calendar_week_offset'] = offset - 1
        st.rerun()
    if c2.button('Today', disabled=offset == 0):
        st.session_state['calendar_week_offset'] = 0
        st.rerun()
    if c4.button('Next 7 days ▶'):
        st.session_state['calendar_week_offset'] = offset + 1
        st.rerun()
    start = now.date() + timedelta(weeks=offset)
    c3.markdown(f"<div style='text-align:center'><b>{start:%a %d %b} – {start + timedelta(days=6):%a %d %b %Y}"
                "</b></div>", unsafe_allow_html=True)
    items = calendar_items(start=start, days=7, now=now)
    if not items:
        st.info('Nothing in these 7 days yet. Add fixed events, tasks with deadlines, or save a study plan.')
    else:
        st.altair_chart(calendar_chart(items, start, 7), width='stretch')
        counts = {k: sum(shown_kind(i) == k for i in items) for k in KIND_COLOURS}
        st.caption(' · '.join(f'{v} {k.lower()}' for k, v in counts.items() if v or k in ('Fixed event', 'Deadline'))
                   + ' in these 7 days. ◆ marks a deadline. Hover for details.')
    day_options = [start + timedelta(days=i) for i in range(7)]
    default = day_options.index(now.date()) if now.date() in day_options else 0
    chosen = st.radio('Daily agenda', day_options, index=default, horizontal=True,
                      format_func=lambda d: d.strftime('%a %d'))
    agenda = day_agenda(items, chosen)
    show_day_chart(chosen, now, key='calendar_day_chart')     # version 1.9
    if agenda:
        show_table(agenda_rows(agenda))
    else:
        st.caption(f'No items on {chosen:%A %d %B}.')
    st.divider()
    st.subheader('📲 Get alerts on your phone')
    st.write('Download your classes, saved academic tasks and deadlines for the next 60 days as a calendar file '
             'and import it into Google Calendar, Outlook or your phone calendar. It then alerts you 15 minutes '
             'before each academic task and one day and one hour before each deadline, even when StudyFlow is '
             'closed.')
    st.download_button('⬇️ Download calendar file (.ics)', data=ics_export(now=now),
                       file_name='studyflow_calendar.ics', mime='text/calendar')
    st.caption('The file is a copy: download it again after you change your plan. Google Calendar: Settings → '
               'Import & export → Import.')


# ------------------------------------------------------------------------ reminders
def answer_reminder(item: dict, action: str, minutes: int | None = None) -> None:
    """Acknowledge, dismiss or snooze a reminder, then show the result (Home and Reminder Centre)."""
    try:
        respond_to_reminder(item['id'], action=action, now=local_now(),
                            snooze_minutes=int(minutes) if action == 'Snooze' else None)
    except DATA_ERRORS as exc:
        st.error(str(exc))
    else:
        flash_success({'Acknowledge': f"Reminder for “{item['task_title']}” acknowledged.",
                       'Dismiss': 'Reminder dismissed — recorded for adaptive timing.',
                       'Snooze': f'Reminder snoozed for {minutes} minutes.'}[action])


def reminder_card(item: dict, prefix: str, *, compact: bool = False) -> None:
    """One due reminder with its actions. ``compact`` (Home panel, version 1.11) puts the snooze lengths in a
    pop-over instead of a drop-down."""
    with st.container(border=True, key=f'{prefix}_reminder_{item["id"]}'):
        heading = f"{reminder_kind(item['kind'])} · {item['task_title']}"
        if compact:
            icon = '🔴' if item['priority_level'] == 'High' else '🟠' if item['priority_level'] == 'Medium' else '🔵'
            st.markdown(f'{icon} **{heading}**')
            st.caption(item['explanation'])
            # Acknowledge on its own row, Snooze and Dismiss under it, so no label is cut short in the narrow panel
            if st.button('✓ Acknowledge', key=f'{prefix}_ack_{item["id"]}', width='stretch', type='primary',
                         help='I have seen it; this reminder is done.'):
                answer_reminder(item, 'Acknowledge')
            b, c = st.columns(2, gap='small')
            # Only the lengths that end before the event or deadline itself
            left = datetime.fromisoformat(item['target_at']) - local_now()
            lengths = [m for m in SNOOZE_OPTIONS if timedelta(minutes=m) < left]
            with b.popover('💤 Snooze', width='stretch', help='Remind me again later.'):
                for minutes in lengths:
                    if st.button(f'{minutes} min', key=f'{prefix}_snooze_{minutes}_{item["id"]}', width='stretch'):
                        answer_reminder(item, 'Snooze', minutes)
                if not lengths:
                    st.caption('It starts too soon to snooze.')
            if c.button('✕ Dismiss', key=f'{prefix}_dismiss_{item["id"]}', width='stretch',
                        help='Not needed; StudyFlow learns from dismissed reminders.'):
                answer_reminder(item, 'Dismiss')
            return
        (st.warning if item['priority_level'] == 'High' else st.info)(heading)
        st.write(item['explanation'])
        st.caption('Reminder due: ' + fmt_dt(item['scheduled_at']) + ' · Event/deadline: '
                   + fmt_dt(item['target_at']) + ' · '
                   + ('Previously snoozed' if item['status'] == 'Snoozed' else 'New alert'))
        a, b, c, d = st.columns([1.15, 1.1, 1.1, 2.0])
        length = d.selectbox('Snooze minutes', SNOOZE_OPTIONS, index=1, key=f'snooze_duration_{item["id"]}')
        for column, label, action in ((a, '✓ Acknowledge', 'Acknowledge'), (b, 'Dismiss', 'Dismiss'),
                                      (c, 'Snooze', 'Snooze')):
            if column.button(label, key=f'{action}_{item["id"]}'):
                answer_reminder(item, action, int(length))


def reminder_centre() -> None:
    now = local_now()
    st.title('🔔 Adaptive reminder centre')
    st.caption('Priority-aware in-app reminders for deadlines and planned academic tasks that adapt to your '
               'snooze and dismiss history (FR3).')
    cfg = get_reminder_settings()
    due = due_reminders(now=now)
    history = list_reminders()
    c1, c2, c3 = st.columns(3)
    c1.metric('Due now', len(due))
    c2.metric('Pending / snoozed', sum(r['status'] in ('Pending', 'Snoozed') for r in history))
    c3.metric('Handled', sum(r['status'] in ('Acknowledged', 'Dismissed') for r in history))
    if st.button('🔄 Check for reminders now'):
        sync_reminders(now=local_now())
        st.rerun()
    if not cfg['enabled']:
        st.warning('In-app reminders are disabled. Re-enable them under Study Preferences.')
    elif is_quiet_hour(now, cfg):
        st.info(f"Quiet hours are active ({cfg['quiet_start']}–{cfg['quiet_end']} MYT). Reminders are held.")
    st.subheader('Alerts requiring attention')
    if not due:
        st.success('No reminders currently require action.')
    for item in due:
        reminder_card(item, 'centre')
    st.divider()
    st.subheader('Upcoming reminders')
    upcoming = [r for r in history if r['status'] in ('Pending', 'Snoozed')
                and datetime.fromisoformat(r['scheduled_at']) > now]
    if upcoming:
        # Version 1.4: one row per deadline or session, listing all its reminder times, instead of one row each.
        groups: dict[tuple, list[dict]] = {}
        for r in sorted(upcoming, key=lambda x: x['scheduled_at']):
            groups.setdefault((r['task_title'], r['kind'].split()[0], r['target_at']), []).append(r)
        show_table([{'Task': title, 'For': 'Deadline' if kind.lower().startswith('deadline') else 'Academic task',
                     'Deadline / start (MYT)': fmt_dt(target),
                     'Reminders at (MYT)': ' · '.join(datetime.fromisoformat(r['scheduled_at']).strftime('%a %d %b %I:%M %p')
                                                       for r in items),
                     'Priority': items[0]['priority_level'],
                     'Status': 'Snoozed' if any(r['status'] == 'Snoozed' for r in items) else 'Pending'}
                    for (title, kind, target), items in sorted(groups.items(), key=lambda g: g[0][2])][:40])
        st.caption(f'{len(upcoming)} reminder(s) for {len(groups)} deadline(s) and academic task(s).')
    else:
        st.caption('No scheduled upcoming reminders. Add tasks and plan academic tasks to generate alerts.')
    with st.expander('Reminder history and audit trail'):
        handled = 'Handled (acknowledged, dismissed, cancelled)'
        filter_status = st.selectbox('Show status', [handled, 'All', 'Pending', 'Snoozed', 'Acknowledged',
                                                     'Dismissed', 'Cancelled'], key='reminder_status_filter')
        rows = (history if filter_status == 'All' else
                [r for r in history if r['status'] not in ('Pending', 'Snoozed')] if filter_status == handled else
                [r for r in history if r['status'] == filter_status])
        if rows:
            show_table([{'Task': r['task_title'], 'Type': reminder_kind(r['kind']), 'Reminder': fmt_dt(r['scheduled_at']),
                         'Target': fmt_dt(r['target_at']), 'Status': r['status'], 'Snoozes': r['snooze_count']}
                        for r in sorted(rows, key=lambda x: x['id'], reverse=True)[:100]])
        else:
            st.caption('No reminders match this status.')
    with st.expander('How does the adaptive reminder engine work?'):
        st.markdown(dedent('''
        1. **Priority-sensitive deadline reminders:** High priority — 24 h, 3 h and 30 min before the deadline;
           Medium — 3 h and 30 min; Low — 30 min.
        2. **Academic-task reminders:** 5, 15, 30 or 60 minutes before each saved academic task (your choice).
        3. **Adaptation:** two snoozes on a task move its final reminder from 30 to 60 minutes; two dismissals
           drop the earliest non-essential reminder. The closest deadline reminder is never removed.
        4. **Consistency:** reminders are reconciled each time the app runs; completing, deleting or rescheduling
           cancels outdated alerts, and event keys prevent duplicates.
        5. **Quiet hours** hold alerts until they end.

        **Limitation:** in-app only — no push notification, e-mail or SMS when the app is closed.'''))


# ---------------------------------------------------------------------------- chatbot
QUICK_QUESTIONS = ('What should I prioritise first?', 'Help me plan my day', 'Suggest a study plan for this week',
                   'What is due this week?', 'How much time should I study each day?',
                   'Can I finish all my tasks in time?', 'What classes do I have tomorrow?',
                   'When am I busy this week?', 'I finished my task')


def chat_quick_buttons(texts, prefix: str, columns: int = 3) -> str | None:
    """Example or follow-up question buttons; returns the one pressed (version 1.8, shared since 1.11)."""
    cols = st.columns(columns)
    picked = None
    for index, text in enumerate(texts):
        if cols[index % columns].button(text, key=f'{prefix}_{index}_{text}', width='stretch'):
            picked = text
    return picked


def clear_chat() -> None:
    st.session_state['chat_messages'] = []
    for key in ('chat_pending_action', 'chat_last_change', 'chat_follow_ups'):
        st.session_state.pop(key, None)


def ask_chat(question: str) -> None:
    """Answer one question and keep it in the shared conversation (💬 AI Chatbot page and the Home panel).

    Live LLM settings are the ones last chosen on the chatbot page; without them the offline assistant answers."""
    live = st.session_state.get('chat_live') or {}
    pending = st.session_state.get('chat_pending_action')
    if pending and pending['action'] == 'save_blocks':
        st.session_state.pop('chat_pending_action', None)   # a new question skips the unsaved suggestion
    messages = st.session_state.setdefault('chat_messages', [])
    prior = [{'role': m['role'], 'content': m['content']} for m in messages]
    messages.append({'role': 'user', 'content': question})
    env = llm_settings()
    try:
        response = answer_question(question, now=local_now(), history=prior, api_key=live.get('api_key', ''),
                                   consent=live.get('consent', False), model=live.get('model', env['model']),
                                   base_url=live.get('base_url', env['base_url']),
                                   last_change=st.session_state.get('chat_last_change'))
    except (ValueError, ChatbotError, sqlite3.Error) as exc:
        response = {'mode': 'error', 'intent': '-', 'text': '⚠️ ' + str(exc), 'proposal': None, 'elapsed_ms': 0}
    mode_label = {'offline': 'Offline assistant', 'llm': 'Live LLM — check critical details',
                  'offline_fallback': 'Live AI unavailable — offline answer', 'confirmation': 'Needs confirmation',
                  'clarify': 'Needs more detail', 'error': 'Error'}[response['mode']]
    messages.append({
        'role': 'assistant', 'content': response['text'],
        'meta': f"{mode_label} · intent: {response['intent']} · read by "
                f"{response.get('understood_by', 'rules')}"
                + (f" ({response['nlu']['confidence']:.0%} sure)"
                   if response.get('nlu') and response.get('understood_by') == 'language model' else '')
                + f" · {response['elapsed_ms']:.0f} ms"})
    if response.get('proposal'):
        st.session_state['chat_pending_action'] = response['proposal']
    st.session_state['chat_follow_ups'] = response.get('follow_ups') or []
    st.session_state['chat_messages'] = messages[-30:]


def run_chat_change(change: dict) -> None:
    """Version 1.8: run a confirmed change and keep its undo record (only the last one)."""
    try:
        outcome, undo = apply_action(change, now=local_now())
    except DATA_ERRORS as exc:
        st.session_state['chat_messages'].append({'role': 'assistant', 'content': '⚠️ ' + str(exc)})
        st.session_state['chat_follow_ups'] = []
    else:
        st.session_state['chat_messages'].append({'role': 'assistant', 'content': '✅ ' + outcome})
        if change['action'] == 'undo':
            st.session_state.pop('chat_last_change', None)
            st.session_state['chat_follow_ups'] = ['What is due this week?', 'Help me plan my day']
        else:
            st.session_state['chat_last_change'] = undo
            st.session_state['chat_follow_ups'] = after_change_follow_ups(change['action'])
    st.session_state.pop('chat_pending_action', None)
    st.rerun()


def chat_pending_controls(prefix: str) -> dict | None:
    """Confirm / cancel (or save / not now) for the change the assistant proposed; returns it."""
    pending = st.session_state.get('chat_pending_action')
    narrow = prefix == 'side'     # the left panel is narrow, so its button labels are shorter
    if pending and pending['action'] == 'save_blocks':
        # Version 1.4: a plan suggestion can be saved straight from the chat. Typing a new question skips it.
        with st.container(border=True):
            st.info(f"{pending['count']} suggested academic task(s) are not saved yet: " + '; '.join(
                f"{block_type(b)}: {b['task_title']} {fmt_dt(b['start_at'])}" for b in pending['blocks'][:4])
                + ('…' if pending['count'] > 4 else '') + '.')
            ok_col, cancel_col = st.columns(2)
            if ok_col.button(f"💾 Save {pending['count']}" if narrow else f"💾 Save these {pending['count']}",
                             type='primary', key=f'{prefix}_save_blocks', width='stretch'):
                run_chat_change(pending)
            if cancel_col.button('Not now', key=f'{prefix}_skip_blocks', width='stretch'):
                st.session_state.pop('chat_pending_action', None)
                st.session_state['chat_messages'].append({'role': 'assistant',
                                                          'content': 'Okay, the blocks were not saved.'})
                st.rerun()
    elif pending:
        with st.container(border=True):
            st.warning('Pending confirmation: ' + pending_summary(pending) + ' Nothing has been changed yet.')
            ok_col, cancel_col = st.columns(2)
            label = 'Undo it' if pending['action'] == 'undo' else '✓ Confirm' if narrow else 'Confirm change'
            if ok_col.button(label, type='primary', key=f'{prefix}_confirm', width='stretch'):
                run_chat_change(pending)
            if cancel_col.button('Cancel', key=f'{prefix}_cancel', width='stretch'):
                st.session_state.pop('chat_pending_action', None)
                st.session_state['chat_messages'].append({'role': 'assistant',
                                                          'content': 'Change cancelled; no data was modified.'})
                st.rerun()
    return pending


def chatbot_page() -> None:
    st.title('💬 AI productivity chatbot')
    st.caption('Ask about your tasks and schedule in natural language (FR5). Answers are grounded on your saved data.')
    env = llm_settings()
    st.session_state.setdefault('chat_messages', [])
    public = st.session_state.get('public_mode', False)
    if public:
        typed_key, base_url, model, consent = '', env['base_url'], env['model'], False
    else:
        with st.expander('Chatbot mode and AI provider', expanded=False):
            typed_key = st.text_input('API key (kept only in this browser session)', type='password',
                                      value=st.session_state.get('chat_api_key', ''),
                                      help='Or set STUDYFLOW_LLM_API_KEY / OPENAI_API_KEY before launching.')
            st.session_state['chat_api_key'] = typed_key
            base_url = st.text_input('OpenAI-compatible base URL', value=env['base_url'],
                                     help='Default https://api.openai.com/v1. A local server such as '
                                          'http://localhost:11434/v1 (Ollama) needs no key.')
            model = st.text_input('Model', value=env['model'])
            consent = st.checkbox('I agree to send a limited, redacted task/schedule snapshot to this AI provider',
                                  value=False, key='chat_consent')
    api_key = '' if public else (typed_key or env['api_key'])
    live = consent and (api_key or is_local_endpoint(base_url))
    # Version 1.11: remembered for the assistant panel on Home (widget values are dropped when the page changes)
    st.session_state['chat_live'] = {'api_key': api_key, 'base_url': base_url, 'model': model, 'consent': consent}
    if live:
        st.success('Live LLM mode: answers come from the configured model using your current data.')
    else:
        st.info('Offline assistant mode (**not an LLM**: every answer is computed from your saved data). ' +
                ('The live LLM mode is switched off in the public test version.' if public else
                 'Configure a provider and give consent for open-ended conversation.'))
    # Version 1.7: the StudyFlow language model reads the message (English, Malay, Manglish); rules are the fallback
    nlu_service.start()
    nlu = nlu_service.status()
    if nlu['ready']:
        st.caption(f"🧠 **Language model on** ({nlu['detail']}): your message is read by the StudyFlow model "
                   'trained on Malaysian student messages, used when it is at least '
                   f"{nlu['confidence']:.0%} sure; otherwise the rules decide. It only reads messages and never "
                   'changes data by itself.')
    elif nlu['state'] in ('starting', 'downloading', 'loading'):
        st.caption(f"🧠 {nlu['detail'] or 'Starting the language model ...'} The rules answer until it is ready.")
    else:
        st.caption(f"🧠 Language model not available ({nlu['detail'] or nlu['state']}); the rules answer.")
    st.info('**Privacy:** live mode sends task titles, deadlines, priorities, planned sessions and reminders '
            '(descriptions excluded; e-mails and long numbers masked) only after you opt in. '
            'Chat text is not stored in the database.', icon='🔒')
    # Version 1.8: example buttons while the chat is empty; afterwards, follow-up buttons that fit the last answer.
    def quick_buttons(texts, prefix: str) -> None:
        picked = chat_quick_buttons(texts, prefix)
        if picked:
            st.session_state['chat_queued_question'] = picked
            st.rerun()
    if not st.session_state['chat_messages']:
        st.caption('Try a question:')
        quick_buttons(QUICK_QUESTIONS, 'quick')
        st.caption('You can also change things by chatting, for example “I have AI tutorial every Tuesday 2-4pm”, '
                   '“I finished tonight\'s session”, “move my 8pm session to 9pm”, “the essay will take 5 hours”, '
                   '“delete task #3” or “undo”. Every change asks you to confirm first.')
    else:
        with st.expander('More example questions'):
            quick_buttons(QUICK_QUESTIONS, 'quick')
    # Version 1.4: the conversation scrolls inside its own box and the input sits under it. A chat input pinned to
    # the bottom of the page made Streamlit keep the whole page "stuck to the bottom", which could pull the page
    # back down (twitching) while a student scrolled up to the top.
    if st.session_state['chat_messages']:
        with st.container(height=480, border=True, key='chat_history'):
            for item in st.session_state['chat_messages']:
                with st.chat_message(item['role']):
                    st.markdown(item['content'])
                    if item.get('meta'):
                        st.caption(item['meta'])
    else:
        st.caption('Your conversation will appear here. Ask a question below or press one of the examples.')
    pending = chat_pending_controls('chat')
    follow = st.session_state.get('chat_follow_ups') or []
    if follow and st.session_state['chat_messages'] and (not pending or pending['action'] == 'save_blocks'):
        st.caption('Ask next:')
        quick_buttons(follow, 'follow')
    if st.button('Clear conversation', key='chat_clear'):
        clear_chat()
        st.rerun()
    with st.container(key='chat_input_box'):   # inside a container, so the input is not pinned to the page bottom
        typed = st.chat_input('Ask StudyFlow… e.g. “I have an exam next Monday” or “Move task #2 to Friday 5pm”',
                              max_chars=1000,
                              disabled=bool(pending) and pending['action'] != 'save_blocks')
    question = typed or st.session_state.pop('chat_queued_question', None)
    if question:
        with st.spinner('Thinking…'):
            ask_chat(question)
        st.rerun()


# ---------------------------------------------------------------------------- insights
def productivity_page() -> None:
    now = local_now()
    st.title('📈 Productivity insights')
    st.caption('Effectiveness indicators from your own records (RO3). Descriptive only — not a grade prediction.')
    data = productivity_insights(now=now, days=7)
    t, p, r, c = data['tasks'], data['planning'], data['reminders'], data['chatbot']
    a, b, cc, d = st.columns(4)
    a.metric('Completion rate', pct_text(t['completion_rate_pct']), help='Completed tasks ÷ all tasks')
    b.metric('On-time completion', pct_text(t['on_time_completion_rate_pct']),
             help='Tasks completed before their deadline ÷ completed tasks')
    cc.metric('Overdue open tasks', t['overdue_open'])
    d.metric('Plan coverage (7 days)', pct_text(p['plan_coverage_pct']),
             help='Planned study minutes ÷ estimated minutes of tasks due in the next 7 days')
    a, b, cc, d = st.columns(4)
    a.metric('Recommendation acceptance', pct_text(p['recommendation_acceptance_rate_pct']),
             help='Saved recommended blocks ÷ recommended blocks shown when saving')
    b.metric('Reminder acceptance', pct_text(r['acceptance_rate_pct']),
             help='Acknowledged ÷ (acknowledged + dismissed) reminders')
    cc.metric('Schedule conflicts', p['future_schedule_conflicts'])
    d.metric('Mean chatbot response', '—' if c['mean_response_ms'] is None else f"{c['mean_response_ms']:.0f} ms")
    st.subheader('Next 7 days: planned study vs fixed commitments')
    frame = pd.DataFrame(data['daily'])
    frame['Day'] = pd.to_datetime(frame['date']).dt.strftime('%a %d %b')
    long = frame.melt(id_vars=['Day', 'deadlines'], value_vars=['planned_minutes', 'fixed_event_minutes'],
                      var_name='Type', value_name='Minutes')
    long['Type'] = long['Type'].map({'planned_minutes': 'Planned study', 'fixed_event_minutes': 'Fixed events'})
    chart = alt.Chart(long).mark_bar(cornerRadius=3).encode(
        x=alt.X('Day:N', sort=list(frame['Day']), title=None),
        y=alt.Y('Minutes:Q', stack=True),
        color=alt.Color('Type:N', scale=alt.Scale(domain=['Planned study', 'Fixed events'],
                                                  range=['#2563EB', '#94A3B8']), legend=alt.Legend(orient='top', title=None)),
        tooltip=['Day', 'Type', 'Minutes', alt.Tooltip('deadlines:Q', title='Deadlines that day')]).properties(height=280)
    st.altair_chart(chart, width='stretch')
    with st.expander('Raw indicator values'):
        st.json(data)
    st.download_button('Download insights (JSON)', data=json.dumps(data, indent=2, ensure_ascii=False),
                       file_name='studyflow_insights.json', mime='application/json')
    st.caption(data['note'])


# -------------------------------------------------------------------------- evaluation
def evaluation_centre() -> None:
    st.title('🔬 Evaluation and verification centre')
    st.caption('Read-only integrity audit, reproducible AI scenario evaluation, SUS scoring and the survey results.')
    st.subheader('1 · Read-only data integrity audit')
    st.write('Checks your saved tasks, planned academic tasks and reminders without changing them.')
    if st.button('Run data integrity audit', type='primary'):
        try:
            st.session_state['audit_report'] = read_only_audit(now=local_now())
        except DATA_ERRORS as exc:
            st.error(f'Could not complete audit: {exc}')
    report = st.session_state.get('audit_report')
    if report:
        sm = report['summary']
        col1, col2, col3 = st.columns(3)
        col1.metric('Checks passed', f"{sm['checks_passed']}/{sm['checks_total']}")
        col2.metric('Active tasks', sm['active'])
        col3.metric('Saved academic tasks', sm['study_blocks'])
        show_table(pd.DataFrame(report['checks']))
        st.caption(f"Snapshot: {report['audit_time_myt']} MYT. {report['scope']}")
        buffer = StringIO()
        writer = csv.DictWriter(buffer, fieldnames=['test_id', 'check', 'status', 'issue_count', 'detail'])
        writer.writeheader()
        writer.writerows(report['checks'])
        st.download_button('Download audit CSV', data=buffer.getvalue(), file_name='studyflow_audit.csv',
                           mime='text/csv')
    st.divider()
    st.subheader('2 · AI feature scenario evaluation (synthetic, temporary database)')
    st.write('Runs the prioritisation cases, the six proposal scheduling scenarios (similar deadlines, '
             'distant high-priority task, short vs long tasks, overlapping activities, deadline change, '
             'limited time) plus randomised workloads, the reminder cases and the chatbot test sets. '
             'Everything runs in a temporary database; your own data is not touched.')
    if st.button('Run AI scenario evaluation (about 10 seconds)'):
        from evaluation.ai_scenarios import run_all
        with st.spinner('Running scenarios…'):
            st.session_state['ai_eval'] = run_all(random_workloads=100)
    result = st.session_state.get('ai_eval')
    if result:
        show_table(pd.DataFrame(result['summary']))
        with st.expander('Scenario details'):
            show_table(pd.DataFrame(result['cases']))
        sched = next((d for d in result['details'] if d['feature'] == 'Scheduling'), None)
        if sched:
            with st.expander('Scheduling strategy comparison on random workloads'):
                show_table(pd.DataFrame(sched['strategy_comparison']))
        st.caption('Full evidence (300 random workloads): `python -m evaluation.run_all`.')
    st.divider()
    st.subheader('3 · System Usability Scale (SUS) calculator')
    st.write('Enter one participant’s ten answers (1 = strongly disagree … 5 = strongly agree). Nothing is stored.')
    with st.form('sus_form'):
        answers = [st.select_slider(f'Q{n}', options=[1, 2, 3, 4, 5], value=3, key=f'sus_{n}') for n in range(1, 11)]
        submitted = st.form_submit_button('Calculate SUS for this response')
    if submitted:
        st.success(f'SUS score: {sus_score(answers):.1f} / 100 (one response, not an overall mean).')
    st.info('After collecting real, consented and anonymised responses, run '
            '`python -m evaluation.analyze_user_survey --input data/user_evaluation_responses.csv`. '
            'See docs/USER_EVALUATION_GUIDE.md. Never invent participant data.')
    st.divider()
    survey_results()


def _rating_rows(stats: dict, label: str) -> pd.DataFrame:
    return pd.DataFrame([{label: name, 'Mean (1–5)': round(v['mean'], 2), 'Agree (4–5)': f"{v['agree_pct']:.0f}%",
                          'Answers': v['n']} for name, v in stats.items()])


def _bar_chart(frame: pd.DataFrame, label: str, value: str, title: str, domain: tuple, fmt: str):
    """Horizontal bars, one hue, sorted by value. Each name sits above its bar, so long names fit on a phone."""
    sort = list(frame.sort_values(value, ascending=False, kind='stable')[label])   # same order in every layer
    base = alt.Chart(frame).encode(y=alt.Y(f'{label}:N', sort=sort, axis=None),
                                   tooltip=[alt.Tooltip(f'{label}:N'), alt.Tooltip(f'{value}:Q', format=fmt)])
    x = alt.X(f'{value}:Q', scale=alt.Scale(domain=domain), title=None, axis=alt.Axis(grid=True, tickCount=5))
    bars = base.mark_bar(cornerRadiusEnd=4, height=14, color='#2E6BE6').encode(x=x)
    names = base.mark_text(align='left', baseline='bottom', dy=-9, color='#31333F').encode(
        x=alt.value(0), text=f'{label}:N')
    values = base.mark_text(align='left', dx=4, color='#31333F').encode(x=x, text=alt.Text(f'{value}:Q', format=fmt))
    return (bars + names + values).properties(title=title, height=46 * len(frame))


def survey_results() -> None:
    from evaluation.survey_report import TASKS, load_survey_results
    st.subheader('4 · Survey results (real responses, anonymised totals)')
    results = load_survey_results()
    if not results:
        st.info('The survey summary files are not on this computer (docs/evidence/*_summary.json).')
        return
    st.caption('Totals and averages from the two real surveys; no names or written comments. '
               'Full tables: docs/SURVEY_RESULTS.md.')
    req, ev, det = results.get('requirements'), results.get('evaluation'), results.get('evaluation_details')
    tabs = st.tabs([f"Requirement survey ({req['respondents']} respondents)" if req else 'Requirement survey',
                    f"User evaluation ({ev['participants']} participants)" if ev else 'User evaluation'])
    with tabs[0]:
        if not req:
            st.info('Summary file not available.')
        else:
            st.write('Asked before development: which study-planning problems students have and which features '
                     'they want. Scale 1–5; "Agree" = answered 4 or 5.')
            c1, c2, c3 = st.columns(3)
            c1.metric('Respondents', req['respondents'])
            c2.metric('Most wanted feature', req['feature_ranking_by_mean'][0].split(' ', 1)[-1].capitalize())
            would_use = req['attitudes_1to5']['would use during semester']['mean']
            c3.metric('Would use it (1–5)', f'{would_use:.2f}')
            features = _rating_rows(req['feature_importance_1to5'], 'Feature')
            st.altair_chart(_bar_chart(features, 'Feature', 'Mean (1–5)', 'Importance of each feature (mean, 1–5)',
                                       (0, 5), '.2f'), width='stretch')
            with st.expander('Problems, attitudes and preferences'):
                show_table(_rating_rows(req['problems_agreement_1to5'], 'Problem'))
                show_table(_rating_rows(req['attitudes_1to5'], 'Statement'))
                left, right = st.columns(2)
                for column, key, title in ((left, 'reminder_timing', 'Reminder time (several allowed)'),
                                           (right, 'session_length', 'Study session length')):
                    column.caption(title)
                    with column:
                        show_table(pd.DataFrame([{'Answer': k, 'Respondents': v} for k, v in req[key].items()]))
    with tabs[1]:
        if not ev:
            st.info('Summary file not available.')
        else:
            st.write('Participants used the public test version, did eight tasks (T1–T8) and answered the System '
                     'Usability Scale (SUS) and a feedback form.')
            c1, c2 = st.columns(2)
            c3, c4 = st.columns(2)
            c1.metric('Mean SUS (68 = average)', f"{ev['sus_mean']:.1f}", f"{ev['sus_mean'] - 68:+.1f} vs 68")
            c2.metric('Mean task success', f"{ev['task_success_mean_pct']:.1f}%")
            c3.metric('Usefulness', f"{ev['usefulness_mean_1to5']:.1f} / 5")
            c4.metric('Confidence before → after', f"{ev['confidence_before_mean_1to5']:.1f} → "
                      f"{ev['confidence_after_mean_1to5']:.1f}", f"{ev['confidence_mean_difference']:+.1f}")
            if det and 'task_success_pct' in det:
                tasks = pd.DataFrame([{'Task': f'{t} {TASKS.get(t, "")}', 'Success (%)': pct}
                                      for t, pct in det['task_success_pct'].items()])
                st.altair_chart(_bar_chart(tasks, 'Task', 'Success (%)', 'Task success (% of participants)',
                                           (0, 100), '.0f'), width='stretch')
            if det and 'ai_feature_ratings_1to5' in det:
                with st.expander('Ratings of the AI features'):
                    show_table(_rating_rows(det['ai_feature_ratings_1to5'], 'Statement'))
            st.caption(f"SUS range {ev['sus_min']:g}–{ev['sus_max']:g}, median {ev['sus_median']:g}. "
                       f"{ev.get('interpretation_warning', '')}")


# ---------------------------------------------------------------------- fixed schedule
def fixed_schedule() -> None:
    st.title('📅 Fixed schedule and commitments')
    st.caption('Classes, exams and other unavailable times. The scheduler never plans study over them, and an '
               'event that clashes with another event or a saved academic task is refused with the reason.')
    if view_switch('event_view', EVENT_VIEWS) == 0:
        with st.form('event_form', clear_on_submit=True):
            title = st.text_input('Event title *', placeholder='e.g. Software Engineering lecture')
            kind = st.selectbox('Event type', EVENT_TYPES)
            day = st.date_input('Event date (first time)', value=local_now().date())
            c0, c00 = st.columns(2)
            repeat = c0.number_input('Repeat weekly for (weeks)', min_value=1, max_value=14, value=1,
                                     help='Create the same class for several consecutive weeks.')
            also = c00.multiselect('Also on these weekdays (optional)', WEEKDAY_NAMES,
                                   help='For a class held on several days, e.g. Monday and Wednesday. '
                                        'The weekday of the event date is always included.')
            c1, c2 = st.columns(2)
            start = c1.time_input('Start time (MYT)', value=time(9, 0))
            end = c2.time_input('End time (MYT)', value=time(11, 0))
            if st.form_submit_button('Save fixed event', type='primary'):
                created, problems = 0, []
                weekdays = sorted({day.weekday(), *(WEEKDAY_NAMES.index(d) for d in also)})
                monday = day - timedelta(days=day.weekday())
                dates = [monday + timedelta(weeks=week, days=wd) for week in range(int(repeat)) for wd in weekdays]
                for when in [d for d in dates if d >= day]:
                    try:
                        create_event(title=title, event_type=kind, start_at=join_datetime(when, start),
                                     end_at=join_datetime(when, end))
                        created += 1
                    except DATA_ERRORS as exc:
                        problems.append(f'{when:%d %b}: {exc}')
                if problems:
                    st.error('Some events were not saved:\n\n' + '\n\n'.join(f'- {p}' for p in problems))
                if created and not problems:
                    flash_success(f'{created} fixed event(s) saved.')
                elif created:
                    st.success(f'{created} fixed event(s) saved.')
    else:
        events = list_events()
        if not events:
            st.info('No fixed events have been saved.')
            return
        now = local_now()
        show_future = st.toggle('Hide past events', value=True)
        shown = [e for e in events if not show_future or datetime.fromisoformat(e['end_at']) >= now] or events
        ticked = selectable_table([{'ID': e['id'], 'Event': e['title'], 'Type': e['event_type'],
                                    'Start (MYT)': fmt_dt(e['start_at']), 'End (MYT)': fmt_dt(e['end_at'])}
                                   for e in shown], 'event_table')
        delete_selected(ticked, {e['id']: f"#{e['id']} · {e['title']} · {fmt_dt(e['start_at'])}" for e in shown},
                        'fixed event', delete_each(delete_event), 'event_table')
        st.caption('Tick the boxes in front of rows to delete several fixed events at once.')
        choices = {f"#{e['id']} · {e['title']} · {fmt_dt(e['start_at'])}": e for e in shown}
        event = choices[st.selectbox('Select fixed event', list(choices))]
        a, b = datetime.fromisoformat(event['start_at']), datetime.fromisoformat(event['end_at'])
        with st.form(f"edit_event_{event['id']}"):
            st.caption('Edit this event. Clashes with other events or saved academic tasks are checked.')
            new_title = st.text_input('Event title', value=event['title'])
            new_kind = st.selectbox('Event type', EVENT_TYPES, index=EVENT_TYPES.index(event['event_type']))
            c1, c2, c3 = st.columns(3)
            new_day = c1.date_input('Date', value=a.date())
            new_start = c2.time_input('Start', value=a.time())
            new_end = c3.time_input('End', value=b.time())
            if st.form_submit_button('Save event changes', type='primary'):
                try:
                    update_event(event['id'], title=new_title, event_type=new_kind,
                                 start_at=join_datetime(new_day, new_start), end_at=join_datetime(new_day, new_end))
                except DATA_ERRORS as exc:
                    st.error(str(exc))
                else:
                    flash_success('Fixed event updated.')


# ------------------------------------------------------------------------- preferences
def apply_study_preset() -> None:
    choice = st.session_state.get('study_preset')
    if choice in STUDY_PRESETS:
        st.session_state['pref_start'], st.session_state['pref_end'] = STUDY_PRESETS[choice]


def preferences_page() -> None:
    st.title('⚙️ Study preferences, reminders and privacy')
    prefs = get_preferences()
    st.subheader('Study preferences')
    st.caption('Tell StudyFlow when you like to study. New study plans only use these hours and days.')
    st.session_state.setdefault('pref_start', time.fromisoformat(prefs['study_start']))
    st.session_state.setdefault('pref_end', time.fromisoformat(prefs['study_end']))
    st.selectbox('Quick preset (fills the times below)', ['Choose…', *STUDY_PRESETS], key='study_preset',
                 on_change=apply_study_preset, help='Pick the time of day you focus best, then save.')
    with st.form('study_preferences'):
        c1, c2, c3 = st.columns(3)
        start = c1.time_input('Earliest study time', key='pref_start')
        end = c2.time_input('Latest study time', key='pref_end')
        break_mins = c3.number_input('Break between academic tasks (min)', min_value=0, max_value=120,
                                     value=prefs['break_minutes'], step=5)
        gap_mins = st.number_input('Gap before and after classes and fixed events (min)', min_value=0,
                                   max_value=120, value=int(prefs.get('event_gap_minutes', 15)), step=5,
                                   help='Study is not planned straight before or after a class, so you have time '
                                        'to get there, get back and rest. Default 15 minutes.')
        saved_days = [WEEKDAY_NAMES[int(c)] for c in prefs.get('study_days') or '0123456']
        d1, d2 = st.columns([2, 1])
        days = d1.multiselect('Study days', WEEKDAY_NAMES, default=saved_days,
                              help='For example, leave out Sunday if you never study on Sundays.')
        saved_limit = int(prefs.get('max_daily_minutes', DEFAULT_DAILY_MINUTES))
        hours = d2.number_input('Most study per day (hours, 0 = no limit)', min_value=0.0, max_value=24.0,
                                value=saved_limit / 60, step=0.5,
                                help='New plans place at most this much study on one day and spread long '
                                     'tasks over several days. Default 4 hours.')
        if st.form_submit_button('Save preferences', type='primary'):
            try:
                set_preferences(study_start=start, study_end=end, break_minutes=int(break_mins),
                                study_days=''.join(str(WEEKDAY_NAMES.index(d)) for d in days),
                                max_daily_minutes=int(round(hours * 60)), event_gap_minutes=int(gap_mins))
            except DATA_ERRORS as exc:
                st.error(str(exc))
            else:
                for key in ('pref_start', 'pref_end'):
                    st.session_state.pop(key, None)
                flash_success('Study preferences saved.')
    st.caption('Changes affect new schedule suggestions, not sessions you already saved.')
    st.subheader('Reminder preferences')
    cfg = get_reminder_settings()
    with st.form('reminder_settings'):
        enabled = st.checkbox('Enable in-app reminders', value=bool(cfg['enabled']))
        c1, c2, c3 = st.columns(3)
        quiet_from = c1.time_input('Quiet hours begin (MYT)', value=time.fromisoformat(cfg['quiet_start']))
        quiet_to = c2.time_input('Quiet hours end (MYT)', value=time.fromisoformat(cfg['quiet_end']))
        lead = c3.selectbox('Study-session reminder lead (min)', SNOOZE_OPTIONS,
                            index=SNOOZE_OPTIONS.index(int(cfg['study_lead_minutes'])))
        early = st.checkbox('Also remind me one week and three days before every deadline',
                            value=bool(cfg.get('early_deadline_reminders', 0)),
                            help='Most students in the requirement survey wanted an early reminder one week '
                                 'before a deadline.')
        if st.form_submit_button('Save reminder preferences', type='primary'):
            try:
                set_reminder_settings(enabled=enabled, quiet_start=quiet_from, quiet_end=quiet_to,
                                      study_lead_minutes=int(lead), early_deadline_reminders=bool(early))
            except DATA_ERRORS as exc:
                st.error(str(exc))
            else:
                flash_success('Reminder preferences saved.')
    st.caption('Quiet hours may cross midnight (e.g. 22:00–08:00). Equal times disable quiet hours.')
    st.subheader('Data and privacy')
    if st.session_state.get('public_mode'):
        st.write('On this test website your data is in a private, temporary database that only this browser can '
                 'open, with a copy in this browser. You can export or permanently erase it.')
    else:
        st.write('All data stays in a local SQLite file on this computer. You can export or permanently erase it.')
    c1, c2 = st.columns(2)
    with c1:
        if st.button('Prepare data export'):
            st.session_state['export_payload'] = json.dumps(export_all_data(now=local_now()), indent=2,
                                                            ensure_ascii=False)
        if st.session_state.get('export_payload'):
            st.download_button('Download my data (JSON)', data=st.session_state['export_payload'],
                               file_name='studyflow_export.json', mime='application/json')
    with c2:
        with st.expander('Erase all data permanently'):
            typed = st.text_input('Type DELETE to confirm', key='erase_confirm')
            if st.button('Erase everything', disabled=typed != 'DELETE'):
                counts = reset_all_data(confirmation=typed)
                for key in ('plan_preview', 'export_payload', 'audit_report', 'chat_pending_action'):
                    st.session_state.pop(key, None)
                flash_success('All records erased: ' + ', '.join(f'{v} {k}' for k, v in counts.items()))


# ------------------------------------------------------------------------------- main
# ------------------------------------------------------------------- section overviews
def feature_card(column, page: str, about: str, details: list[str], button: str) -> None:
    """One bordered card on an overview page: what the feature is for, live details and an Open button."""
    with column.container(border=True):
        st.markdown(f'#### {page}')
        st.caption(about)
        st.markdown('\n'.join(f'- {d}' for d in details))
        st.button(button, key=f'open_{page}', type='primary', width='stretch', on_click=go_to, args=(page,))


def timetable_overview() -> None:
    now = local_now()
    st.title('🗂️ Manage Timetable')
    st.caption('Your tasks, classes, study plan and calendar in one place. Choose a feature below, or use the '
               'switch at the top of the page.')
    tasks = list_tasks()
    open_tasks = [t for t in tasks if t['status'] != 'Completed']
    metrics = calculate_metrics(tasks, now=now)
    week_end = now + timedelta(days=7)
    events = [e for e in list_events() if datetime.fromisoformat(e['end_at']) >= now]
    events_week = [e for e in events if datetime.fromisoformat(e['start_at']) < week_end]
    blocks = list_study_blocks()
    upcoming = [b for b in blocks if datetime.fromisoformat(b['end_at']) > now]
    planned_week = sum(int((datetime.fromisoformat(b['end_at']) - datetime.fromisoformat(b['start_at'])
                            ).total_seconds() // 60) for b in upcoming if datetime.fromisoformat(b['start_at']) < week_end)
    prefs = get_preferences()
    limit = daily_limit(prefs)
    items = calendar_items(start=now.date(), days=7, now=now)
    today = day_agenda(items, now.date())
    nxt = events[0] if events else None
    future = [t for t in open_tasks if datetime.fromisoformat(t['deadline']) >= now]
    next_due = min(future, key=lambda t: t['deadline']) if future else None

    st.markdown('**Suggested order:** ① add your classes → ② add your tasks → ③ plan study time → '
                '④ check the week.')
    row1 = st.columns(2)
    feature_card(row1[0], '📅 Fixed Schedule', 'Classes, exams, work shifts and other times you are busy. '
                 'Study is never planned over them.',
                 [f'**{len(events_week)}** fixed event(s) in the next 7 days',
                  f"Next: **{nxt['title']}**, {fmt_dt(nxt['start_at'])}" if nxt else 'No upcoming events yet',
                  'A class can repeat weekly on several weekdays'], 'Open Fixed Schedule →')
    feature_card(row1[1], '✅ Task Management', 'Add, edit, complete and delete assignments, exams, projects '
                 'and personal tasks.',
                 [f"**{metrics['active']}** open task(s) · **{metrics['due_next_7_days']}** due in 7 days · "
                  f"**{metrics['overdue']}** overdue",
                  f"Next deadline: **{next_due['title']}**, {fmt_dt(next_due['deadline'])}" if next_due
                  else 'No upcoming deadlines',
                  'Tick several tasks to complete them at once'], 'Open Task Management →')
    row2 = st.columns(2)
    missed = missed_sessions(now)
    feature_card(row2[0], '📆 Schedule Recommendations', 'Let StudyFlow find free study time around your '
                 'classes and deadlines (📝 do assignment, 📖 study / revise), then save the ones you want.',
                 [f'**{len(upcoming)}** upcoming academic task(s), **{_hours(planned_week)}** in the next 7 days',
                  f'Daily limit: **{limit / 60:g} h**' if limit else 'Daily limit: none',
                  f'⚠️ **{len(missed)}** missed academic task(s) to mark done or re-plan' if missed
                  else 'Nothing missed'], 'Open Schedule Recommendations →')
    feature_card(row2[1], '🗓️ Weekly Calendar', 'See classes, academic tasks and deadlines for the next 7 days, '
                 'and download them to your phone calendar.',
                 [f'**{len(today)}** item(s) today · **{len(items)}** in the next 7 days',
                  f"**{sum(i['kind'] == 'Deadline' for i in items)}** deadline(s) in the next 7 days",
                  'Calendar file (.ics) for phone alerts'], 'Open Weekly Calendar →')


def _hours(minutes: int) -> str:
    return f'{minutes // 60} h {minutes % 60:02d} min' if minutes >= 60 else f'{minutes} min'


def technical_overview() -> None:
    st.title(TECHNICAL)
    st.caption('How StudyFlow ranks your tasks, your productivity figures, and tools used to test and evaluate '
               'the system. Most students do not need this section day to day.')
    demo_records_box()
    ranked = [t for t in rank_tasks(list_tasks(), now=local_now()) if t['status'] != 'Completed']
    levels = {level: sum(t['priority_level'] == level for t in ranked) for level in ('High', 'Medium', 'Low')}
    insights = productivity_insights(now=local_now(), days=7)
    cols = st.columns(3)
    feature_card(cols[0], '🧠 Priority Recommendations', 'The ranked list of your open tasks with a breakdown of '
                 'why each task scores as it does.',
                 [f"**{levels['High']}** high · **{levels['Medium']}** medium · **{levels['Low']}** low priority",
                  f"Top task: **{ranked[0]['title']}** ({ranked[0]['priority_score']:.1f}/100)" if ranked
                  else 'No open tasks to rank',
                  'Score = deadline urgency, importance, nearby deadlines, difficulty'],
                 'Open Priority Recommendations →')
    feature_card(cols[1], '📈 Productivity Insights', 'Figures from your own records: completion, on-time work, '
                 'plan coverage and how you respond to reminders.',
                 [f"Completion rate: **{pct_text(insights['tasks']['completion_rate_pct'])}**",
                  f"On-time completion: **{pct_text(insights['tasks']['on_time_completion_rate_pct'])}**",
                  f"Plan coverage (7 days): **{pct_text(insights['planning']['plan_coverage_pct'])}**"],
                 'Open Productivity Insights →')
    feature_card(cols[2], '🔬 Evaluation Centre', 'Checks used for the project evaluation. Nothing here changes '
                 'your data.',
                 ['Read-only data integrity audit', 'AI scenario evaluation on a temporary database',
                  'System Usability Scale (SUS) calculator', 'Results of the two surveys'],
                 'Open Evaluation Centre →')


def demo_records_box() -> None:
    """Version 1.12: sample demo records (moved here from the left panel) and what this copy of StudyFlow is."""
    with st.container(border=True, key='demo_records'):
        text, action = st.columns([3, 1], vertical_alignment='center')
        text.markdown('**🧪 Sample demo records** — fictional tasks and classes for trying StudyFlow out. They are '
                      'added only when there are no tasks or fixed events yet.')
        where = ('Public test version: your data is private to this browser.'
                 if st.session_state.get('public_mode') else
                 'Single-user local prototype · data stored in SQLite on this computer.')
        text.caption(f'StudyFlow AI version {APP_VERSION} · {where}')
        if action.button('Load sample demo records', key='load_demo', width='stretch',
                         help='Only works when there are no tasks or fixed events.'):
            from seed_demo import seed
            flash_success(seed())


SECTION_OVERVIEWS = {TIMETABLE: timetable_overview, TECHNICAL: technical_overview}


def section_page(section: str) -> None:
    """A grouped section: a switch between its overview and its pages (the switch keeps the chosen page)."""
    options = (OVERVIEW, *SECTION_PAGES[section])
    choice = st.radio(section, options, horizontal=True, key=SECTION_VIEW_KEYS[section],
                      label_visibility='collapsed')
    if choice == OVERVIEW:
        SECTION_OVERVIEWS[section]()
    else:
        PAGES[choice]()


def menu_options(section: str) -> dict[str, tuple[str, dict]]:
    """Version 1.12: the drop-down of the Explainability section (called Technical before version 1.15): label → (page, widget state to set)."""
    return {'📋 Overview': (TECHNICAL, {}), **{p: (p, {}) for p in SECTION_PAGES[TECHNICAL]}}


# Version 1.13: the Manage Timetable drop-down has four items; Task and Fixed schedule open their own choices on the
# right. Item → (key, page, {choice: (key, widget state)}).
TIMETABLE_MENU = {
    '✅ Task': ('task', '✅ Task Management',
               {'➕ Add task': ('add', {'task_view': TASK_VIEWS[0]}),
                '📋 View and manage tasks': ('view', {'task_view': TASK_VIEWS[1]})}),
    '📅 Fixed schedule': ('fixed', '📅 Fixed Schedule',
                         {'➕ Add class or fixed event': ('add', {'event_view': EVENT_VIEWS[0]}),
                          '📆 View and manage': ('view', {'event_view': EVENT_VIEWS[1]})}),
    '📆 Schedule Recommendation': ('plan', '📆 Schedule Recommendations', {}),
    '🗓️ Calendar': ('calendar', '🗓️ Weekly Calendar', {}),
}


def timetable_open(page: str, state: dict) -> None:
    """Open a Manage Timetable page (and view), then close the drop-down."""
    go_to(page, **state)
    st.session_state['menu_timetable'] = False
    st.session_state.pop('menu_timetable_item', None)


def timetable_item(label: str) -> None:
    st.session_state['menu_timetable_item'] = label


def timetable_toggled() -> None:
    if not st.session_state.get('menu_timetable'):        # closed: start from the four items next time
        st.session_state.pop('menu_timetable_item', None)


def timetable_menu(active: bool) -> None:
    """The Manage Timetable drop-down: Task, Fixed schedule, Schedule Recommendation and Calendar on the left; a
    click on Task or Fixed schedule shows its choices (add, or view and manage) on the right."""
    chosen = st.session_state.get('menu_timetable_item')
    with st.popover(TIMETABLE, key='menu_timetable', on_change=timetable_toggled,
                    type='primary' if active else 'secondary'):
        # A fixed width, so the drop-down does not shrink (and cut labels short) when the right side fills in
        left, right = st.container(width=500, key='menu_timetable_body').columns(2, gap='small')
        for label, (slug, page, choices) in TIMETABLE_MENU.items():
            if choices:
                left.button(f'{label} ›', key=f'menu_tt_{slug}', width='stretch',
                            type='primary' if chosen == label else 'secondary',
                            on_click=timetable_item, args=(label,))
            else:
                left.button(label, key=f'menu_tt_{slug}', width='stretch', on_click=timetable_open, args=(page, {}))
        if chosen in TIMETABLE_MENU:
            slug, page, choices = TIMETABLE_MENU[chosen]
            for label, (sub, state) in choices.items():
                right.button(label, key=f'menu_tt_{slug}_{sub}', width='stretch',
                             on_click=timetable_open, args=(page, state))
        else:
            right.caption('Choose ✅ Task or 📅 Fixed schedule to see what you can do there.')


MENU_KEYS = {HOME: 'menu_home', TIMETABLE: 'menu_timetable', '💬 AI Chatbot': 'menu_chatbot',
             '🔔 Reminder Centre': 'menu_reminders', '⚙️ Preferences & Privacy': 'menu_preferences',
             TECHNICAL: 'menu_technical'}


def menu_pick(section: str) -> None:
    """Menu-bar drop-down callback: open the chosen page (and view)."""
    choice = st.session_state.get(MENU_KEYS[section])
    target = menu_options(section).get(choice)
    if target:
        go_to(target[0], **target[1])


def lock_app() -> None:
    st.session_state['unlocked'] = False


def menu_bar(section: str) -> None:
    """Version 1.12: the menu bar at the top of every page (it replaces the menu in the left panel, which now holds
    the assistant). Sections with several pages open a drop-down, e.g. Manage Timetable › Task Management › Add
    task; the open section is highlighted, and a breadcrumb under the bar shows where you are."""
    with st.container(horizontal=True, vertical_alignment='center', key='menu_bar', gap='small'):
        for name in SECTIONS:
            kind = 'primary' if name == section else 'secondary'
            if name == TIMETABLE:
                timetable_menu(name == section)
            elif name in SECTION_PAGES:
                st.menu_button(name, list(menu_options(name)), key=MENU_KEYS[name], type=kind,
                               on_click=menu_pick, args=(name,))
            else:
                st.button(name, key=MENU_KEYS[name], type=kind, on_click=go_to, args=(name,))
        if os.environ.get('STUDYFLOW_PASSCODE'):
            st.button('🔒 Lock', key='menu_lock', on_click=lock_app)
    if section != HOME:
        key = SECTION_VIEW_KEYS.get(section)
        sub = st.session_state.get(key, OVERVIEW) if key else OVERVIEW
        st.caption(' › '.join(['Home', section] + ([sub] if sub != OVERVIEW else [])))


# Version 1.4: seven menu sections in the order a student uses them; the Explainability section is last.
PAGES = {
    HOME: dashboard,
    '✅ Task Management': task_management,
    '📅 Fixed Schedule': fixed_schedule,
    '📆 Schedule Recommendations': schedule_recommendations,
    '🗓️ Weekly Calendar': weekly_calendar,
    '💬 AI Chatbot': chatbot_page,
    '🔔 Reminder Centre': reminder_centre,
    '📈 Productivity Insights': productivity_page,
    '⚙️ Preferences & Privacy': preferences_page,
    '🧠 Priority Recommendations': priority_recommendations,
    '🔬 Evaluation Centre': evaluation_centre,
}
SECTIONS = (HOME, TIMETABLE, '💬 AI Chatbot', '🔔 Reminder Centre', '⚙️ Preferences & Privacy', TECHNICAL)


def passcode_gate() -> bool:
    expected = configured_passcode()
    if not expected or st.session_state.get('unlocked'):
        return True
    st.title('🔒 StudyFlow AI is locked')
    with st.form('unlock_form'):
        code = st.text_input('Passcode', type='password')
        if st.form_submit_button('Unlock', type='primary'):
            ok, message = attempt_unlock(st.session_state, code, expected, unix_time())
            if ok:
                st.rerun()
            st.error(message)
    if lockout_remaining(st.session_state, unix_time()):
        st.warning('Temporarily locked after repeated incorrect attempts.')
    st.caption('The passcode is set with the STUDYFLOW_PASSCODE environment variable before launch.')
    return False


def public_settings() -> dict:
    """Environment plus root-level Streamlit secrets (how Streamlit Community Cloud passes settings)."""
    settings = dict(os.environ)
    try:
        for key in ('STUDYFLOW_PUBLIC_DEMO', 'STUDYFLOW_FEEDBACK_URL', 'STUDYFLOW_PUBLIC_DIR'):
            if key not in settings and key in st.secrets:
                settings[key] = str(st.secrets[key])
    except Exception:  # no secrets file: local use
        pass
    return settings


# Browser copy of a public visitor's data (src/browser_backup.py). The script runs in the app page (Streamlit
# components v2) and only uses this site's localStorage; it never sends the data anywhere else.
# Version 1.15.1: the browser also keeps the visitor's database token, which is no longer in the page address, so a
# shared link cannot open another visitor's data. Copies saved by version 1.15 or earlier ("v1" keys) are answered
# as "legacy" (the server moves them to a new token) and removed after the first new save.
BROWSER_STORE_JS = '''
const PREFIX = 'studyflow_ai_backup_v2:';
const LAST = 'studyflow_ai_backup_v2_last';
const OLD_PREFIX = 'studyflow_ai_backup_v1:';
const OLD_LAST = 'studyflow_ai_backup_v1_last';
const answered = new Set();
function read(prefix, last) {
    const token = localStorage.getItem(last);
    const raw = token ? localStorage.getItem(prefix + token) : null;
    return token ? {token: token, payload: raw ? JSON.parse(raw) : null} : null;
}
function removeOldCopies() {
    const old = [];
    for (let i = 0; i < localStorage.length; i++) {
        const key = localStorage.key(i);
        if (key && (key.startsWith(OLD_PREFIX) || key === OLD_LAST)) old.push(key);
    }
    old.forEach((key) => localStorage.removeItem(key));
}
export default function(component) {
    const { data, setTriggerValue } = component;
    if (!data) return;
    try {
        if (data.action === 'save') {
            localStorage.setItem(LAST, data.token);          // the token first: it matters even if the copy is too big
            localStorage.setItem(PREFIX + data.token, JSON.stringify(data.payload));
            removeOldCopies();
        } else if (data.action === 'load' && !answered.has(data.request)) {
            answered.add(data.request);
            let found = read(PREFIX, LAST);
            if (!found) {
                found = read(OLD_PREFIX, OLD_LAST);
                if (found) found.legacy = true;
            }
            setTriggerValue('loaded', found ? Object.assign({found: true}, found) : {found: false});
        }
    } catch (error) {           // storage blocked or full: carry on without the browser copy
        if (data.action === 'load') setTriggerValue('loaded', {found: false, error: String(error)});
    }
}
'''


@st.cache_resource
def browser_store():
    from streamlit.components.v2 import component
    return component('studyflow_browser_store', js=BROWSER_STORE_JS)


def skip_browser_copy() -> None:
    st.session_state['backup_checked'] = True


def start_public_session(settings: dict) -> bool:
    """Give this visitor a private database (see src/public_mode.py).

    Version 1.15.1: the database belongs to the visitor's browser. Its token is kept in the browser's own storage
    and never in the page address, so a copied or shared link cannot open another visitor's data. On every new page
    session the app first asks the browser for its token and saved copy (the copy is used when the server restarted
    after a reboot or sleep). Returns False while waiting for the browser.
    """
    base = public_mode.sessions_dir(settings)
    if 's' in st.query_params:          # links from version 1.15 or earlier carried a token: it is never used
        del st.query_params['s']
    token = st.session_state.get('public_token')
    how = 'kept'
    if token is None:
        answer = None
        if not st.session_state.get('backup_checked'):
            request = st.session_state.setdefault('backup_request', public_mode.new_token())
            result = browser_store()(key='browser_backup_load', data={'action': 'load', 'request': request},
                                     on_loaded_change=lambda: None)
            answer = getattr(result, 'loaded', None)
            if not isinstance(answer, dict):
                st.info('Loading your saved data…', icon='⏳')
                st.button('Start without saved data', on_click=skip_browser_copy)
                return False
            st.session_state['backup_checked'] = True
        token, how = public_mode.choose_database(answer, base)
        token = token or public_mode.new_token()
        st.session_state['public_token'] = token
    set_database_resolver(lambda: public_mode.session_db(st.session_state['public_token'], base))
    path = public_mode.session_db(token, base)
    if path.exists():
        public_mode.touch(path)
        if how == 'restored':
            st.session_state['flash_message'] = 'Welcome back! Your data was restored from this browser.'
        elif how == 'moved':
            st.session_state['flash_message'] = ('Your data is now private to this browser: page links no longer '
                                                 'carry it, so nobody you share a link with can see or change it.')
        return True
    base.mkdir(parents=True, exist_ok=True)
    public_mode.purge_expired(base)
    init_db()
    from seed_demo import seed
    seed()
    st.session_state['flash_message'] = ('Welcome! Fictional example tasks and classes were added so you can try '
                                         'StudyFlow straight away.')
    return True


def save_browser_copy(settings: dict, key: str) -> None:
    """Send a copy of the visitor's database to their browser when it has changed since the last copy."""
    token = st.session_state.get('public_token')
    if not public_mode.valid_token(token):
        return
    path = public_mode.session_db(token, public_mode.sessions_dir(settings))
    mark = browser_backup.fingerprint(path)
    data = None
    if mark and mark != st.session_state.get('backup_mark'):
        try:
            data = {'action': 'save', 'token': token, 'payload': browser_backup.snapshot(path, token)}
            st.session_state['backup_mark'] = mark
        except (OSError, sqlite3.Error):
            data = None
    with st.sidebar:
        browser_store()(key=key, data=data)


def main() -> None:
    st.set_page_config(page_title=PAGE_TITLE, page_icon='🎓', layout='wide')
    st.markdown('''<style>
        .block-container {padding-top: 3.2rem; max-width: 1280px;}
        div[data-testid="stMetric"] {border: 1px solid #E5EAF3; padding: .7rem; border-radius: .75rem;}
        [data-testid="stSidebar"] {background: #F5F8FC;}
        /* Version 1.14: the system's name is the big title of Home; "Home" under it is smaller */
        h1.home-heading {text-align: center; color: #1E3A8A; font-size: 2.75rem; font-weight: 800;
                         line-height: 1.2; margin: .3rem 0 .6rem 0; padding: 0 0 .6rem 0;
                         border-bottom: 3px solid #DBEAFE;}
        .st-key-home_title h1 {font-size: 1.5rem; padding: .3rem 0 0 0;}
        /* Version 1.3: phones and narrow windows -- less padding, smaller headings, readable tables */
        @media (max-width: 640px) {
            .block-container {padding: 3rem .6rem 2rem .6rem;}
            h1 {font-size: 1.55rem !important;}
            h1.home-heading {font-size: 1.7rem !important;}
            .st-key-home_title h1 {font-size: 1.2rem !important;}
            h2, h3 {font-size: 1.15rem !important;}
            div[data-testid="stMetric"] {padding: .45rem;}
            div[data-testid="stMetricValue"] {font-size: 1.4rem;}
        }
    </style>''', unsafe_allow_html=True)
    settings = public_settings()
    public = public_mode.enabled(settings)
    st.session_state['public_mode'] = public
    if not public:
        set_database_resolver(None)          # local prototype: always the one SQLite file (STUDYFLOW_DB)
    elif not start_public_session(settings):
        return
    if not passcode_gate():
        return
    init_db()
    try:  # idempotent reminder reconciliation; there is no background worker
        sync_reminders(now=local_now())
    except DATA_ERRORS as exc:
        st.error(f'Reminder synchronisation problem: {exc}')
    # Version 1.12: the page menu is the bar at the top of each page; the left panel holds only the assistant.
    page = st.session_state.get('nav', HOME)
    if page not in SECTIONS:
        page = st.session_state['nav'] = HOME
    menu_bar(page)
    with st.sidebar:
        sidebar_chat(page)
    if public:
        save_browser_copy(settings, 'browser_backup_save_start')
        st.info('**Test version of a final-year project.** Please use made-up tasks only and do not enter personal '
                'details. Your data is private to this browser: other visitors, even with the same link, get '
                'their own data. A copy is kept in this browser so it comes back after the server restarts.',
                icon='🧪')
    render_flash()
    if page in SECTION_PAGES:
        section_page(page)
    else:
        PAGES[page]()
    if public:
        save_browser_copy(settings, 'browser_backup_save_end')


if __name__ == '__main__':
    main()
