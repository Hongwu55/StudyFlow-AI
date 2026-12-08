"""Helpers for the Streamlit AppTest interface tests.

Version 1.4 groups pages into menu sections, and a switch at the top of a grouped section selects one of its
pages. Version 1.12 moved the menu from the sidebar to a bar at the top of every page: single pages are buttons and
Explainability (called Technical before version 1.15) is a drop-down (st.menu_button) that starts with "📋 Overview". Version 1.13 made Manage Timetable a pop-over
with four items (Task, Fixed schedule, Schedule Recommendation, Calendar); Task and Fixed schedule show their own
choices next to them.
"""
from __future__ import annotations

TIMETABLE = '🗂️ Manage Timetable'
TECHNICAL = '🛠️ Explainability'   # version 1.15: was '🛠️ Technical'
SECTION_PAGES = {
    TIMETABLE: ('✅ Task Management', '📅 Fixed Schedule', '📆 Schedule Recommendations', '🗓️ Weekly Calendar'),
    TECHNICAL: ('🧠 Priority Recommendations', '📈 Productivity Insights', '🔬 Evaluation Centre'),
}
VIEW_KEYS = {TIMETABLE: 'timetable_view', TECHNICAL: 'technical_view'}
SECTIONS = ('🏠 Home', TIMETABLE, '💬 AI Chatbot', '🔔 Reminder Centre', '⚙️ Preferences & Privacy', TECHNICAL)
MENU_KEYS = {'🏠 Home': 'menu_home', TIMETABLE: 'menu_timetable', '💬 AI Chatbot': 'menu_chatbot',
             '🔔 Reminder Centre': 'menu_reminders', '⚙️ Preferences & Privacy': 'menu_preferences',
             TECHNICAL: 'menu_technical'}
ALL_PAGES = ('🏠 Home', *SECTION_PAGES[TIMETABLE], '💬 AI Chatbot', '🔔 Reminder Centre',
             '⚙️ Preferences & Privacy', *SECTION_PAGES[TECHNICAL])


def section_of(page: str) -> str:
    return next((s for s, pages in SECTION_PAGES.items() if page in pages), page)


TIMETABLE_ITEMS = {'✅ Task': 'task', '📅 Fixed schedule': 'fixed', '📆 Schedule Recommendation': 'plan',
                   '🗓️ Calendar': 'calendar'}


def menu_popover(app):
    """The Manage Timetable pop-over block of the menu bar."""
    def walk(node):
        for child in getattr(node, 'children', {}).values():
            if getattr(child, 'type', None) == 'popover':
                yield child
            yield from walk(child)
    return next(walk(app._tree))


def open_timetable(app, item: str, choice: str | None = None):
    """Use the Manage Timetable menu: click an item (e.g. '✅ Task'), then one of its choices ('add' or 'view')."""
    slug = TIMETABLE_ITEMS[item]
    app.button(key=f'menu_tt_{slug}').click().run()
    if choice:
        app.button(key=f'menu_tt_{slug}_{choice}').click().run()
    return app


def open_section(app, section: str):
    """Open a menu-bar section: its button, or the Overview entry of its drop-down. The Manage Timetable menu has
    no Overview entry (version 1.13), so its overview is opened through the session state the menu itself sets."""
    if section == TIMETABLE:
        app.session_state['nav'] = TIMETABLE
        app.session_state[VIEW_KEYS[TIMETABLE]] = '📋 Overview'
        app.run()
    elif section in SECTION_PAGES:
        app.menu_button(key=MENU_KEYS[section]).click('📋 Overview').run()
    else:
        app.button(key=MENU_KEYS[section]).click().run()
    return app


def current_section(app) -> str:
    """The open menu section (Home until another one is chosen)."""
    try:
        return app.session_state['nav']
    except KeyError:
        return '🏠 Home'


def open_page(app, page: str):
    """Open a page by its label, through its menu section when it belongs to one."""
    section = section_of(page)
    open_section(app, section)
    if section != page:
        next(r for r in app.radio if r.key == VIEW_KEYS[section]).set_value(page).run()
    return app
