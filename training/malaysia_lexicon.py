"""Vocabulary for synthetic training messages written the way Malaysian university students chat.

It covers four things:
* Malaysian university study life: programmes common at Malaysian private universities, the compulsory MPU subjects
  (Pengajian Malaysia, TITAS, Bahasa Melayu Komunikasi, ...), FYP, tutorials, labs, e-learning quizzes,
  weightage ("carries 30%"), past-year papers, group assignments and part-time work;
* Malaysian English (Manglish): particles (lah, ah, leh, lor, meh, hor), "got ... or not", "can or not", "settle",
  "dah siap", short forms (tmr, asgmt, pls, u, ur);
* Malay words and phrases used in chat, mixed with English: esok, lusa, minggu depan, Jumaat, 8 malam, tak sempat,
  belum start, tolong, nak, bila, ada ... tak;
* Malaysian dates and times: 11.59pm, 2359, 15/12, 15 Disember, Isnin to Ahad, pukul 5 petang.

Every course code, task and event here is fictional or generic. No real people, student IDs or contact details.
"""
from __future__ import annotations

import random

# ------------------------------------------------------------------ study life
COURSES = (
    'Business Statistics', 'Principles of Accounting', 'Financial Accounting', 'Management Accounting',
    'Microeconomics', 'Macroeconomics', 'Marketing Management', 'Digital Marketing', 'Consumer Behaviour',
    'Organisational Behaviour', 'Business Law', 'Corporate Finance', 'Human Resource Management',
    'Entrepreneurship', 'Business Communication', 'Supply Chain Management', 'Data Structures', 'Database Systems',
    'Software Engineering', 'Web Development', 'Computer Networks', 'Operating Systems', 'Artificial Intelligence',
    'Machine Learning', 'Object-Oriented Programming', 'Mobile App Development', 'Cyber Security',
    'Discrete Mathematics', 'Calculus', 'Linear Algebra', 'Engineering Mathematics', 'Thermodynamics',
    'Circuit Theory', 'Fluid Mechanics', 'Statics', 'Introduction to Psychology', 'Developmental Psychology',
    'Research Methods', 'Social Psychology', 'Hospitality Management', 'Food and Beverage Operations',
    'Event Management', 'Actuarial Mathematics', 'Probability and Statistics', 'Financial Mathematics',
    'Biology', 'Chemistry', 'Physics', 'Communication Studies', 'Media Studies', 'Graphic Design',
    'Architecture Studio', 'Pengajian Malaysia', 'Bahasa Melayu Komunikasi', 'TITAS', 'Hubungan Etnik',
    'Penghayatan Etika dan Peradaban', 'English for Academic Purposes', 'Academic Writing', 'Mandarin 1',
    'Critical Thinking', 'Co-curriculum',
)
COURSE_SHORT = (  # how students actually type course names
    'stats', 'acc', 'accounting', 'fin acc', 'mgmt acc', 'micro', 'macro', 'eco', 'econs', 'mkt', 'marketing',
    'OB', 'biz law', 'corp fin', 'HRM', 'DSA', 'data struct', 'DB', 'database', 'SE', 'web dev', 'networking',
    'OS', 'AI', 'ML', 'OOP', 'calc', 'maths', 'eng maths', 'thermo', 'circuits', 'psych', 'psy', 'research methods',
    'hospitality', 'actuarial', 'prob stats', 'bio', 'chem', 'phy', 'physics', 'MPU', 'PM', 'BM', 'BMK',
    'TITAS', 'HE', 'EAP', 'mandarin', 'cocu', 'FYP', 'capstone',
)
CODE_PREFIXES = ('BUS', 'ACC', 'MKT', 'FIN', 'ECO', 'MGT', 'CSC', 'ITS', 'SEG', 'NET', 'PSY', 'HOS', 'ACT', 'MTH',
                 'ENG', 'MPU', 'COM', 'ARC', 'BIO', 'CHE', 'PHY')
WORK = (
    'assignment', 'individual assignment', 'group assignment', 'report', 'lab report', 'quiz', 'test',
    'midterm', 'mid-term test', 'final exam', 'finals', 'presentation', 'group presentation', 'case study',
    'essay', 'reflection', 'reflective journal', 'poster', 'proposal', 'tutorial', 'tutorial questions',
    'homework', 'worksheet', 'project', 'mini project', 'e-learning quiz', 'online quiz', 'past year paper',
    'past year questions', 'revision', 'mock exam', 'viva', 'portfolio', 'video assignment', 'peer review',
    'literature review', 'practical test', 'coding exercise', 'lab', 'class test', 'pitch deck', 'business plan',
)
WORK_CASUAL = ('asgmt', 'assgn', 'assignment', 'quiz', 'test', 'pres', 'presentation', 'report', 'tut', 'lab',
               'PYQ', 'midterm', 'finals', 'essay', 'proj', 'project', 'hw')
WORK_MALAY = ('tugasan', 'kuiz', 'ujian', 'peperiksaan', 'pembentangan', 'laporan', 'projek', 'esei',
              'tugasan berkumpulan')
SPECIAL_TASKS = (
    'FYP proposal', 'FYP chapter 2', 'FYP report', 'FYP poster', 'FYP presentation', 'capstone logbook',
    'capstone report', 'chapter 3 methodology', 'internship logbook', 'internship report', 'literature review',
    'Pengajian Malaysia essay', 'TITAS quiz', 'BM Komunikasi presentation', 'Hubungan Etnik assignment',
    'EAP essay', 'MUET practice', 'cocu report', 'club proposal paper', 'scholarship essay', 'resume for career fair',
    'group meeting minutes', 'peer evaluation form', 'lab manual', 'tutorial 5', 'chapter 4 notes', 'past year 2024',
)

EVENTS = (  # fixed commitments for "I have ..." statements and class questions
    'lecture', 'tutorial class', 'lab session', 'class', 'group meeting', 'group discussion', 'part-time shift',
    'part-time work', 'tuition class', 'futsal', 'badminton training', 'club meeting', 'CCA', 'gym',
    'driving lesson', 'consultation with my lecturer', 'meeting with my supervisor', 'career fair', 'orientation',
    'volunteer programme', 'hostel meeting', 'family dinner', 'solat Jumaat', 'church service', 'temple visit',
    'open house', 'convocation rehearsal', 'dental appointment', 'interview',
)

# ------------------------------------------------------------------ dates and times
WEEKDAYS_EN = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
WEEKDAYS_SHORT = ('Mon', 'Tue', 'Tues', 'Wed', 'Thu', 'Thurs', 'Fri', 'Sat', 'Sun')
WEEKDAYS_MS = ('Isnin', 'Selasa', 'Rabu', 'Khamis', 'Jumaat', 'Sabtu', 'Ahad')
MONTHS_EN = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec', 'January',
             'February', 'March', 'April', 'June', 'July', 'August', 'September', 'October', 'November', 'December')
MONTHS_MS = ('Januari', 'Februari', 'Mac', 'April', 'Mei', 'Jun', 'Julai', 'Ogos', 'September', 'Oktober',
             'November', 'Disember')
DAY_WORDS_EN = ('today', 'tonight', 'tomorrow', 'tmr', 'tmrw', 'tomorrow night', 'tomorrow morning',
                'day after tomorrow', 'this weekend')
DAY_WORDS_MS = ('esok', 'lusa', 'hari ni', 'hari ini', 'malam ni', 'malam ini', 'petang ni', 'pagi esok',
                'malam esok', 'minggu depan')
TIMES_EN = ('5pm', '5 pm', '5.30pm', '8:30pm', '9am', '10 am', '11.59pm', '11:59pm', '11.59 pm', '2359',
            '23:59', '17:00', '12pm', 'noon', 'midnight', '8pm', '3pm', '2.30pm', '6pm', '10pm', '9.00am', '1pm')
TIMES_MS = ('pukul 5 petang', '8 malam', 'jam 10 pagi', 'pukul 11.59 malam', 'tengah hari', 'tengah malam',
            '9 pagi', '3 petang', 'pukul 2 petang')
RANGES = ('today', 'tonight', 'tomorrow', 'tmr', 'this week', 'next week', 'this weekend', 'the weekend',
          'the next 3 days', 'the next few days', 'this month', 'this sem', 'before finals', 'esok', 'lusa',
          'hari ni', 'minggu ni', 'minggu depan', 'hujung minggu', 'Friday', 'this Friday', 'next Monday', 'Isnin',
          'Jumaat ni', 'study week', 'next 7 days')
NUMBERS = tuple(str(n) for n in range(1, 31))

# ------------------------------------------------------------------ amounts and ratings
DURATIONS = ('1 hour', '1h', '2 hours', '2hrs', '3 hours', '3h', '90 mins', '45 min', '30 minutes', '1.5h',
             '1.5 hours', '1h 30m', 'half an hour', 'an hour', 'about 2 hours', 'around 3 hrs', '4 hours',
             'sejam', '2 jam', '3 jam', 'setengah jam', '30 minit', '1 jam setengah', '20 mins', '5 hours')
IMPORTANCE = ('very important', 'important', 'super important', 'urgent', 'high priority', 'top priority',
              'not that important', 'low priority', 'optional', 'importance 5', 'importance 4', 'priority 3',
              'carries 30%', 'worth 40%', 'carry 20%', '50% of the grade', 'penting', 'sangat penting',
              'important gila', 'not urgent', 'can wait', 'tak penting sangat')
DIFFICULTY = ('quite hard', 'very hard', 'very difficult', 'difficult', 'tough', 'challenging', 'easy',
              'quite easy', 'simple', 'senang je', 'susah', 'susah gila', 'killer', 'difficulty 4', 'difficulty 2',
              'medium', 'not too hard')

# ------------------------------------------------------------------ chat style
PARTICLES_Q = ('ah', 'leh', 'har', 'hor', 'meh', 'or not', 'ya', 'bro', 'sis', 'pls')
PARTICLES_S = ('lah', 'lor', 'liao', 'already', 'wei', 'bro', 'ya', 'pls', 'thanks', 'tq')
OPENERS = ('eh', 'bro', 'hi', 'hey', 'yo', 'sis', 'hello', 'boss', 'ok', 'hmm', 'aiyo', 'alamak', 'wah')
EMOJI = ('😭', '🙏', '😅', '🥲', '✅', '😩', '👍', '🤔', '🔥')
SHORT_FORMS = {  # whole-word replacements typical of student chat
    'you': ('u',), 'your': ('ur',), 'please': ('pls', 'plz'), 'tomorrow': ('tmr', 'tmrw', 'tomolo'),
    'assignment': ('asgmt', 'assgn', 'assignmt'), 'what': ('wat', 'wht'), 'are': ('r',), 'because': ('bcos', 'cuz'),
    'okay': ('ok', 'okie'), 'thanks': ('tq', 'thx', 'tqvm'), 'with': ('w',), 'tonight': ('tonite', 'tnight'),
    'presentation': ('pres', 'presentation'), 'before': ('b4',), 'already': ('alr', 'dy'), 'about': ('abt',),
    'want': ('wan', 'wanna'), 'going to': ('gonna',), 'don\'t': ('dont', 'dun'),
    'can\'t': ('cant', 'cannot'), 'I am': ('im', "I'm"), 'what\'s': ('whats',), 'study': ('study', 'stdy'),
    'lecturer': ('lect', 'lecturer'), 'tutorial': ('tut', 'tutorial'), 'should': ('shld', 'should'),
}


def course_code(rng: random.Random) -> str:
    return f'{rng.choice(CODE_PREFIXES)}{rng.randint(1, 4)}{rng.randint(0, 9)}{rng.randint(0, 9)}{rng.randint(1, 9)}'


def task_name(rng: random.Random) -> str:
    """A fictional task title as a Malaysian student would type it."""
    roll = rng.random()
    if roll < 0.30:
        name = f'{rng.choice(COURSES)} {rng.choice(WORK)}'
    elif roll < 0.48:
        name = f'{rng.choice(COURSE_SHORT)} {rng.choice(WORK_CASUAL)}'
    elif roll < 0.58:
        name = f'{course_code(rng)} {rng.choice(WORK)}'
    elif roll < 0.68:
        name = f'{rng.choice(WORK)} for {rng.choice(COURSES)}'
    elif roll < 0.78:
        name = rng.choice(SPECIAL_TASKS)
    elif roll < 0.86:
        name = f'{rng.choice(WORK_MALAY)} {rng.choice(COURSES)}'
    elif roll < 0.93:
        name = f'{rng.choice(COURSES)} {rng.choice(("assignment", "quiz", "tutorial", "lab", "test"))} ' \
               f'{rng.randint(1, 6)}'
    else:
        name = rng.choice(WORK)
    return name


def event_name(rng: random.Random) -> str:
    roll = rng.random()
    if roll < 0.55:
        return rng.choice(EVENTS)
    if roll < 0.85:
        return f'{rng.choice(COURSES)} {rng.choice(("lecture", "tutorial", "lab", "class"))}'
    return f'{rng.choice(COURSE_SHORT)} {rng.choice(("lecture", "tut", "lab", "class"))}'


def _clock(rng: random.Random) -> str:
    return rng.choice(TIMES_EN) if rng.random() < 0.8 else rng.choice(TIMES_MS)


def _ordinal(day: int) -> str:
    if 11 <= day <= 13:
        return f'{day}th'
    return f'{day}{ {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")}'


def _date(rng: random.Random) -> str:
    day, month = rng.randint(1, 28), rng.randint(1, 12)
    form = rng.random()
    if form < 0.30:
        return f'{day}/{month}'
    if form < 0.55:
        return f'{day} {rng.choice(MONTHS_EN[:12])}'
    if form < 0.68:
        return f'{rng.choice(MONTHS_EN[:12])} {day}'
    if form < 0.78:
        return f'{_ordinal(day)} {rng.choice(MONTHS_EN[12:] + MONTHS_EN[:12])}'
    if form < 0.90:
        return f'{day} {rng.choice(MONTHS_MS)}'
    return f'{day}.{month}'


def _day(rng: random.Random) -> str:
    form = rng.random()
    if form < 0.30:
        return rng.choice(DAY_WORDS_EN[:8])
    if form < 0.45:
        return rng.choice(DAY_WORDS_MS[:9])
    if form < 0.62:
        return f'{rng.choice(("this", "next", "", ""))} {rng.choice(WEEKDAYS_EN)}'.strip()
    if form < 0.72:
        return f'{rng.choice(("this", "next", ""))} {rng.choice(WEEKDAYS_SHORT)}'.strip()
    if form < 0.84:
        return f'{rng.choice(WEEKDAYS_MS)}{rng.choice(("", "", " ni", " ini", " depan"))}'
    return _date(rng)


# Day words that already say morning/night (or a whole week), so adding "at 5pm" would contradict them.
_HAS_PART_OF_DAY = frozenset(('tonight', 'tomorrow night', 'tomorrow morning', 'this weekend', 'malam ni', 'malam ini',
                              'petang ni', 'pagi esok', 'malam esok', 'minggu depan'))


def due_when(rng: random.Random) -> str:
    """A point in time for a deadline: "next Fri 11.59pm", "esok 8 malam", "15/12 at 5pm"."""
    day = _day(rng)
    form = rng.random()
    if form < 0.40 or day in _HAS_PART_OF_DAY:
        return day
    clock = _clock(rng)
    if form < 0.70:
        return f'{day} {clock}'
    if form < 0.85:
        return f'{day} at {clock}'
    return f'{clock} {day}'


def range_when(rng: random.Random) -> str:
    return rng.choice(RANGES) if rng.random() < 0.75 else _day(rng)


def task_ref(rng: random.Random) -> str:
    n = rng.randint(1, 40)
    return rng.choice((f'#{n}', f'#{n}', f'task {n}', f'task #{n}', f'no. {n}', f'number {n}'))
