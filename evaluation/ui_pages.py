"""Helpers for the Streamlit AppTest interface tests.

Version 1.4 groups pages into menu sections: the sidebar menu selects a section, and a switch at the top of
a grouped section selects one of its pages.
"""
from __future__ import annotations

TIMETABLE = '🗂️ Manage Timetable'
TECHNICAL = '🛠️ Technical'
SECTION_PAGES = {
    TIMETABLE: ('✅ Task Management', '📅 Fixed Schedule', '📆 Schedule Recommendations', '🗓️ Weekly Calendar'),
    TECHNICAL: ('🧠 Priority Recommendations', '📈 Productivity Insights', '🔬 Evaluation Centre'),
}
VIEW_KEYS = {TIMETABLE: 'timetable_view', TECHNICAL: 'technical_view'}
ALL_PAGES = ('🏠 Home', *SECTION_PAGES[TIMETABLE], '💬 AI Chatbot', '🔔 Reminder Centre',
             '⚙️ Preferences & Privacy', *SECTION_PAGES[TECHNICAL])


def section_of(page: str) -> str:
    return next((s for s, pages in SECTION_PAGES.items() if page in pages), page)


def open_page(app, page: str):
    """Open a page by its label, through its menu section when it belongs to one."""
    section = section_of(page)
    app.sidebar.radio[0].set_value(section).run()
    if section != page:
        next(r for r in app.radio if r.key == VIEW_KEYS[section]).set_value(page).run()
    return app
