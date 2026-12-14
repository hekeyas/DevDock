"""Request-local events from the host and its tools; no model tokens or source text."""

from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock
from time import time

from app.services.errors import DesktopError

_current = ContextVar("agent_run", default=None)
_runs = {}
_lock = Lock()


def note(message):
    run = _current.get()
    if run is not None:
        with _lock:
            run["events"].append({"at": time(), "message": message[:360]})
            del run["events"][:-50]


def status(key):
    with _lock:
        row = _runs.get(key)
        return {**row, "events": list(row["events"])} if row else None


@contextmanager
def track(key):
    if not key:
        yield
        return
    now = time()
    with _lock:
        for old in [
            k
            for k, r in _runs.items()
            if r["state"] != "running" and now - r["finished"] > 600
        ]:
            del _runs[old]
        if key in _runs:
            raise DesktopError("运行编号重复。", 409)
        row = {"state": "running", "started": now, "events": []}
        _runs[key] = row
    token = _current.set(row)
    state = "failed"
    try:
        note("已接收任务")
        yield
        state = "done"
    finally:
        with _lock:
            row.update(state=state, finished=time())
        _current.reset(token)
