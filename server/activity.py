"""Global event bus: activity feed + agent stream push over SSE.
Every outgoing string is passed through shorten() so the UI never shows
full machine paths (drive letters, /home/..., temp dirs)."""
import os
import queue
import re
import tempfile
import threading
import time

_lock = threading.Lock()
_subscribers = []          # list of queue.Queue
_history = []              # recent events for late joiners
MAX_HISTORY = 600
_counter = [0]

# absolute-looking paths: Windows drive paths and common unix roots
# (negative lookbehind keeps URLs like https://... untouched)
_ABS_RE = re.compile(
    r"(?<![A-Za-z])(?:[A-Za-z]:[\\/]|[\\/](?:home|Users|tmp|var|opt|usr|etc|proc|root)/)"
    r"[^\s\"'<>|*?;,)\]}]+")


def shorten(text):
    """Replace machine-absolute paths with friendly short forms."""
    if not isinstance(text, str) or not text:
        return text
    try:
        from . import util
        data = os.path.abspath(util.DATA_DIR)
        base = os.path.abspath(util.BASE_DIR)
        text = text.replace(data, "data").replace(base, "app")
    except Exception:
        pass
    try:
        home = os.path.expanduser("~")
        if home and home not in ("/", "~", ""):
            text = text.replace(home, "~")
    except Exception:
        pass
    try:
        tmp = tempfile.gettempdir()
        if tmp and tmp not in ("/", "~", ""):
            text = text.replace(tmp, "temp")
    except Exception:
        pass

    def _short(m):
        s = m.group(0)
        parts = [p for p in re.split(r"[\\/]+", s) if p]
        if len(parts) <= 2:
            return s
        return "…/" + "/".join(parts[-2:])

    return _ABS_RE.sub(_short, text)


def subscribe():
    q = queue.Queue(maxsize=1000)
    with _lock:
        _subscribers.append(q)
        snapshot = list(_history)
    return q, snapshot


def unsubscribe(q):
    with _lock:
        if q in _subscribers:
            _subscribers.remove(q)


def emit(event):
    """Publish an event dict to every SSE subscriber + keep history."""
    if not isinstance(event, dict):
        return
    event.setdefault("t", time.time())
    for k in ("text", "result", "message", "args"):
        if isinstance(event.get(k), str):
            event[k] = shorten(event[k])
    with _lock:
        _counter[0] += 1
        event["id"] = _counter[0]
        _history.append(event)
        del _history[:-MAX_HISTORY]
        targets = list(_subscribers)
    for q in targets:
        try:
            q.put_nowait(event)
        except queue.Full:
            try:
                q.get_nowait()
                q.put_nowait(event)
            except Exception:
                pass


def activity(text, level="info", **extra):
    ev = {"type": "activity", "level": level, "text": str(text)}
    ev.update(extra)
    emit(ev)


def history(limit=200):
    with _lock:
        return list(_history[-limit:])
