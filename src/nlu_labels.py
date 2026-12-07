"""Label schema of the StudyFlow chatbot language model (shared by ``training/`` and the app).

The trained model reads one chat message and returns
* one **intent**: what the student wants (23 labels, below), and
* **slots**: the parts of the message that carry details (task name, date, duration, ...),
  tagged per token in BIO form (B- = first token of a slot, I- = inside, O = outside).

The model only *understands* the message. Every answer is still computed from the student's own data by
``src/chatbot_service.py``, and every change (intents in ``ACTION_INTENTS``) is still shown as a proposal that the
student must confirm. Changing this file means retraining the model: bump ``SCHEMA_VERSION``.
"""
from __future__ import annotations

SCHEMA_VERSION = 1

# intent -> (what it means, the existing chatbot code that answers it)
INTENTS: dict[str, tuple[str, str]] = {
    # changes to the student's data (always confirmed first)
    'create_task': ('Add a new task, e.g. "add Accounting quiz due Friday 5pm"', 'propose_create_action'),
    'new_commitment': ('A statement about upcoming work, e.g. "I got a quiz next Tuesday"', 'propose_from_statement'),
    'update_deadline': ('Move a task\'s deadline, e.g. "lecturer extended the report to Monday"',
                        'propose_move_action'),
    'mark_done': ('A task is finished, e.g. "dah siap lab report"', 'propose_done_by_name / propose_status_action'),
    'mark_not_started': ('Undo a completion, e.g. "reopen #3, not done yet"', 'propose_status_action'),
    'save_blocks': ('Accept the suggested study blocks, e.g. "ok save the plan"', 'save_offer / confirm_action'),
    # questions answered from the database
    'deadlines': ('What is due / pending / overdue', 'offline_answer: deadlines'),
    'task_lookup': ('Details of one named task', 'offline_answer: task_lookup'),
    'priority': ('What to do first and why', 'offline_answer: priority'),
    'schedule_suggestion': ('Make a study plan', 'offline_answer: schedule_suggestion'),
    'today_plan': ('What to do today / tonight', 'offline_answer: today_plan'),
    'classes': ('Classes and fixed commitments on a day', 'offline_answer: classes'),
    'free_time': ('Free time and how busy a period is', 'offline_answer: free_time'),
    'feasibility': ('Can the work still be finished in time', 'offline_answer: feasibility'),
    'workload': ('How much time to spend studying', 'offline_answer: workload'),
    'cannot_finish': ('Falling behind, missed a session, no time', 'offline_answer: cannot_finish'),
    'reminders': ('Reminders and alerts', 'offline_answer: reminders'),
    'preferences': ('Study hours, breaks and other settings', 'offline_answer: preferences'),
    'sessions': ('Saved study sessions', 'offline_answer: sessions'),
    'overview': ('Progress and summary', 'offline_answer: overview'),
    'help': ('What the chatbot can do', 'offline_answer: help'),
    # conversation outside the planner
    'small_talk': ('Greetings and thanks, e.g. "hi", "tq"', 'short friendly reply'),
    'out_of_scope': ('Anything the planner cannot do, e.g. weather, food, writing an essay', 'polite refusal + help'),
}
INTENT_NAMES: tuple[str, ...] = tuple(INTENTS)
ACTION_INTENTS = frozenset({'create_task', 'new_commitment', 'update_deadline', 'mark_done', 'mark_not_started',
                            'save_blocks'})

# slot -> meaning
SLOTS: dict[str, str] = {
    'TASK': 'Name of a task or piece of work ("Microeconomics tutorial 3", "FYP proposal")',
    'TASK_REF': 'Task number ("#4", "task 4")',
    'WHEN': 'A date, time or period ("next Friday 5pm", "esok 8 malam", "this week")',
    'DURATION': 'How long the work takes ("2 hours", "sejam", "90 mins")',
    'IMPORTANCE': 'How important it is ("very important", "carries 30%", "penting")',
    'DIFFICULTY': 'How hard it is ("quite hard", "susah gila", "easy")',
}
SLOT_NAMES: tuple[str, ...] = tuple(SLOTS)
BIO_LABELS: tuple[str, ...] = ('O',) + tuple(f'{p}-{s}' for s in SLOT_NAMES for p in ('B', 'I'))

# The rule-based chatbot (classify_intent / answer_question) uses older names for some intents.
RULE_INTENT_TO_SCHEMA = {'fallback': 'out_of_scope', 'set_status': 'mark_done'}


# ---------------------------------------------------------------- tokens <-> slot spans (training and app share these)
def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def token_tags(text: str, offsets, spans) -> list[str | None]:
    """BIO tag for every token from its character offsets. ``None`` = special/empty token (ignored in the loss).

    A token belongs to a slot when it overlaps the slot's characters; the first such token gets B-, the rest I-.
    """
    tags: list[str | None] = []
    previous = None
    for start, end in offsets:
        start, end = _trim(text, int(start), int(end))
        if start >= end:
            tags.append(None)
            continue
        hit = next((i for i, span in enumerate(spans) if start < span['end'] and end > span['start']), None)
        if hit is None:
            tags.append('O')
        else:
            tags.append(('I-' if previous == hit else 'B-') + spans[hit]['label'])
        previous = hit
    return tags


def decode_spans(text: str, offsets, tags) -> list[dict]:
    """Turn predicted BIO tags back into character spans: [{label, start, end, text}]."""
    spans: list[dict] = []
    current = None
    for (start, end), tag in zip(offsets, tags):
        start, end = _trim(text, int(start), int(end))
        if start >= end:
            continue  # special/empty tokens do not break a span
        if not tag or tag == 'O':
            current = None
            continue
        prefix, label = tag.split('-', 1)
        if current is not None and prefix == 'I' and current['label'] == label:
            current['end'] = end
        else:
            current = {'label': label, 'start': start, 'end': end}
            spans.append(current)
    for span in spans:
        span['text'] = text[span['start']:span['end']]
    return spans
