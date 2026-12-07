"""Version 1.7: the trained StudyFlow language model inside the chatbot, with the rules as the fallback.

The model (``src/nlu_model.py``, trained on the Sunway HPC, ``training/``) only *reads* a message: it returns the
intent and the details in it (task name, date, duration, ...). The chatbot still computes every answer from the
student's own data and still asks before any change. The model is used when it is at least ``CONFIDENCE`` sure;
otherwise, or when it is missing, cannot load or is switched off, the existing rules answer as before.

Where the model comes from, first match wins:
1. ``STUDYFLOW_NLU_DIR`` (a folder with model.onnx, tokenizer.json, model_config.json);
2. ``models/studyflow-nlu/`` (downloaded here on first use, see below);
3. ``training/outputs/export/studyflow-nlu/`` (the folder the training kit exports to, on the developer's laptop).
If none exists, the zip named in ``models/studyflow-nlu.json`` (a GitHub release asset; the file is too big for the
repository) is downloaded in the background, its SHA-256 is checked and it is unpacked into ``models/``. Until that
has finished, the rules answer. ``STUDYFLOW_NLU=off`` switches the model off (the tests do this).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'models' / 'studyflow-nlu.json'
MODEL_HOME = ROOT / 'models' / 'studyflow-nlu'
DEV_EXPORT = ROOT / 'training' / 'outputs' / 'export' / 'studyflow-nlu'
MODEL_FILES = ('model.onnx', 'tokenizer.json', 'model_config.json')
EXTRA_FILES = ('export_report.json',)
# Chosen on the validation set (training/README.md, "Using the model in the app"): "model when at least 50% sure,
# else the rules" scored 73.7% intent accuracy there, against 72.9% for the model alone and 35.8% for the rules.
CONFIDENCE = 0.5
# A failed download or load (no network, release not published yet, ...) is tried again after this many seconds,
# so the server does not need a restart; the rules answer meanwhile.
RETRY_SECONDS = 300

_lock = threading.Lock()
_state: dict = {'model': None, 'state': 'not started', 'detail': '', 'thread': None, 'failed_at': 0.0}


def enabled(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get('STUDYFLOW_NLU', 'on')).strip().lower() not in ('0', 'off', 'false', 'no')


def local_model_dir() -> Path | None:
    custom = os.environ.get('STUDYFLOW_NLU_DIR', '').strip()
    candidates = [Path(custom)] if custom else [MODEL_HOME, DEV_EXPORT]
    return next((d for d in candidates if all((d / name).is_file() for name in MODEL_FILES)), None)


def manifest() -> dict | None:
    try:
        data = json.loads(MANIFEST.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    url, sha = str(data.get('url', '')), str(data.get('sha256', ''))
    if not url.startswith('https://') or not re.fullmatch(r'[0-9a-f]{64}', sha):
        return None
    return data


def download(info: dict, target: Path = MODEL_HOME, *, opener=urlopen, chunk: int = 1 << 20) -> Path:
    """Download the model zip, check its SHA-256 and size, and unpack only the expected files into ``target``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    limit = int(info.get('bytes') or 600_000_000)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        archive = Path(tmp) / 'model.zip'
        digest, size = hashlib.sha256(), 0
        request = Request(info['url'], headers={'User-Agent': 'StudyFlow-AI'})
        with opener(request, timeout=60) as response, open(archive, 'wb') as out:
            while block := response.read(chunk):
                size += len(block)
                if size > limit:
                    raise ValueError('The model download is larger than expected.')
                digest.update(block)
                out.write(block)
        if digest.hexdigest() != info['sha256']:
            raise ValueError('The downloaded model failed its SHA-256 check and was not used.')
        unpacked = Path(tmp) / 'unpacked'
        unpacked.mkdir()
        with zipfile.ZipFile(archive) as zf:
            for name in MODEL_FILES + EXTRA_FILES:
                member = next((m for m in zf.namelist() if m.rsplit('/', 1)[-1] == name), None)
                if member is None and name in MODEL_FILES:
                    raise ValueError(f'The model zip has no {name}.')
                if member is not None:
                    with zf.open(member) as src, open(unpacked / name, 'wb') as dst:
                        shutil.copyfileobj(src, dst)
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(unpacked), str(target))
    return target


def _load() -> None:
    try:
        folder = local_model_dir()
        if folder is None:
            info = manifest()
            if info is None:
                _set('missing', 'No model files and no download address (models/studyflow-nlu.json).')
                return
            _set('downloading', f"Downloading the language model ({int(info.get('bytes', 0)) / 1e6:.0f} MB) ...")
            folder = download(info)
        _set('loading', 'Loading the language model ...')
        from src.nlu_model import NLUModel
        model = NLUModel(folder)
        model.understand('hello')                    # warm-up, so the first real message is fast
        with _lock:
            _state['model'] = model
        backbone = model.config.get('backbone', 'model').split('/')[-1]
        _set('ready', f"{backbone}, {model.config.get('compression', 'onnx')}")
    except ImportError as exc:
        _set('unavailable', f'onnxruntime/tokenizers are not installed for this Python ({exc.name}).')
    except Exception as exc:  # noqa: BLE001 - the chatbot must keep working with its rules
        _set('error', f'{type(exc).__name__}: {exc}'[:300])


def _set(state: str, detail: str) -> None:
    with _lock:
        _state['state'], _state['detail'] = state, detail
        if state in ('missing', 'error'):
            _state['failed_at'] = time.monotonic()


def start(*, wait: bool = False):
    """Start loading (and if needed downloading) the model in the background; returns the model once ready."""
    if not enabled():
        return None
    with _lock:
        if _state['model'] is not None:
            return _state['model']
        thread = _state['thread']
        if (thread is not None and not thread.is_alive() and _state['state'] in ('missing', 'error')
                and time.monotonic() - _state['failed_at'] >= RETRY_SECONDS):
            thread = None                            # try again
        if thread is None:
            thread = threading.Thread(target=_load, name='studyflow-nlu-loader', daemon=True)
            _state['thread'], _state['state'] = thread, 'starting'
            thread.start()
    if wait:
        thread.join()
    return _state['model']


def status() -> dict:
    with _lock:
        state = 'off' if not enabled() else _state['state']
        return {'state': state, 'detail': _state['detail'] if state != 'off' else 'Switched off (STUDYFLOW_NLU).',
                'ready': state == 'ready', 'confidence': CONFIDENCE}


def understand(text: str) -> dict | None:
    """{intent, confidence, alternatives, slots, used} for one message, or None when the model is not ready."""
    model = start()
    if model is None:
        return None
    try:
        result = model.understand(text)
    except Exception as exc:  # noqa: BLE001
        _set('error', f'{type(exc).__name__}: {exc}'[:300])
        with _lock:
            _state['model'] = None
        return None
    result['used'] = result['confidence'] >= CONFIDENCE
    return result


def slot_values(result: dict | None) -> dict[str, str]:
    """First span text per slot label, e.g. {'TASK': 'Accounting quiz', 'WHEN': 'esok 8 malam'}."""
    values: dict[str, str] = {}
    for span in (result or {}).get('slots', []):
        values.setdefault(span['label'], span['text'].strip(' ,.!?"\''))
    return values


# ----------------------------------------------------- Malay / Manglish -> the English the date parser reads
_MS_DAYS = {'isnin': 'Monday', 'selasa': 'Tuesday', 'rabu': 'Wednesday', 'khamis': 'Thursday', 'jumaat': 'Friday',
            'jumat': 'Friday', 'sabtu': 'Saturday', 'ahad': 'Sunday'}
_MS_MONTHS = {'januari': 'January', 'februari': 'February', 'mac': 'March', 'mei': 'May', 'julai': 'July',
              'ogos': 'August', 'oktober': 'October', 'disember': 'December'}
_DAY_ALT = '|'.join(_MS_DAYS)
_PART_OF_DAY = re.compile(r'\b(?:(?:pukul|pkl|jam)\s+)?(\d{1,2})(?:[.:](\d{2}))?\s*(pagi|petang|ptg|malam|mlm)\b',
                          re.IGNORECASE)
_PHRASES = (  # longest first; applied in order
    (r'\b(?:pagi esok|esok pagi)\b', 'tomorrow 9am'), (r'\b(?:petang esok|esok petang)\b', 'tomorrow 5pm'),
    (r'\b(?:malam esok|esok malam)\b', 'tomorrow 11:59pm'), (r'\bmalam (?:ni|ini)\b', 'tonight'),
    (r'\bpetang (?:ni|ini)\b', 'today 5pm'), (r'\bpagi (?:ni|ini)\b', 'today 9am'),
    (r'\btengah malam\b', 'midnight'), (r'\btengah hari\b', 'noon'),
    (r'\bhari (?:ni|ini)\b|\bharini\b', 'today'), (r'\b(?:esok|besok|esk)\b', 'tomorrow'),
    (r'\blusa\b', 'day after tomorrow'), (r'\bminggu depan\b', 'next week'), (r'\bminggu (?:ni|ini)\b', 'this week'),
    (r'\bhujung minggu\b', 'this weekend'),
    (r'\bsetengah jam\b', '30 minutes'), (r'\bsejam\b', '1 hour'), (r'\b(\d+(?:\.\d+)?)\s*jam\b', r'\1 hours'),
    (r'\b(\d+)\s*minit\b', r'\1 minutes'),
    (r'\b(?:sangat penting|penting sangat|penting gila|super penting)\b', 'very important'),
    (r'\b(?:tak|tidak) penting\b', 'not important'), (r'\bpenting\b', 'important'),
    (r'\b(?:susah gila|sangat susah|susah sangat|payah gila)\b', 'very hard'), (r'\b(?:susah|payah)\b', 'hard'),
    (r'\b(?:senang|mudah)\b', 'easy'),
)
_PHRASES_RX = tuple((re.compile(rx, re.IGNORECASE), new) for rx, new in _PHRASES)


def _clock(match: re.Match) -> str:
    hour, minute, part = int(match.group(1)), match.group(2), match.group(3).lower()
    if part in ('malam', 'mlm') and hour == 12:
        return 'midnight'
    suffix = 'am' if part == 'pagi' or (part in ('malam', 'mlm') and hour < 5) else 'pm'
    return f"{hour}{':' + minute if minute else ''}{suffix}"


def english_dates(text: str) -> str:
    """'esok 8 malam' -> 'tomorrow 8pm', 'Jumaat depan' -> 'next Friday', '15 Disember' -> '15 December'.

    Only Malay date, time, duration, importance and difficulty words change, so English text is left as it is.
    """
    out = _PART_OF_DAY.sub(_clock, text or '')
    out = re.sub(rf'\b({_DAY_ALT})\s+depan\b', lambda m: 'next ' + _MS_DAYS[m.group(1).lower()], out, flags=re.I)
    out = re.sub(rf'\b({_DAY_ALT})\s+(?:ni|ini)\b', lambda m: 'this ' + _MS_DAYS[m.group(1).lower()], out, flags=re.I)
    out = re.sub(rf'\b({_DAY_ALT})\b', lambda m: _MS_DAYS[m.group(1).lower()], out, flags=re.I)
    out = re.sub(r'\b(' + '|'.join(_MS_MONTHS) + r')\b', lambda m: _MS_MONTHS[m.group(1).lower()], out, flags=re.I)
    out = re.sub(r'\b(?:at|by|before|pukul|jam)\s+([01]\d|2[0-3])([0-5]\d)\b', r'at \1:\2', out, flags=re.I)
    out = re.sub(r'\b2359\b', '23:59', out)
    for rx, new in _PHRASES_RX:
        out = rx.sub(new, out)
    return re.sub(r'\s{2,}', ' ', out).strip()
