"""Request-local events from the host and its tools; no model tokens or source text."""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from secrets import token_hex
from threading import Event, Lock
from time import time

from app.services import agent_trace
from app.services.errors import DesktopError

_current = ContextVar("agent_run", default=None)
_runs = {}
_waiting = {}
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
        if not row:
            return None
        result = {**row, "events": list(row["events"])}
        result.pop("_decision", None)
        trace = result.pop("_trace", None)
        if trace:
            result["trace"] = trace.snapshot()
        return result


def plan(steps):
    row = _current.get()
    if row is not None:
        with _lock:
            row["plan"] = list(steps)


def approval(command, directory, timeout):
    """The model can request a decision but cannot resolve one."""
    row = _current.get()
    if row is None:
        return "deny"
    token = token_hex(16)
    ready = Event()
    with _lock:
        _waiting[token] = ready
        row["pending"] = {
            "id": token,
            "command": command,
            "directory": directory,
            "expires": time() + timeout,
        }
    note("等待确认在临时副本中执行命令")
    try:
        trace = agent_trace.current()
        with trace.waiting() if trace else nullcontext():
            ready.wait(timeout)
    finally:
        with _lock:
            _waiting.pop(token, None)
            row.pop("pending", None)
            choice = row.pop("_decision", "deny")
    return choice


def decide(key, token, choice):
    with _lock:
        row = _runs.get(key)
        pending = row.get("pending") if row else None
        if (
            not pending
            or pending["id"] != token
            or pending["expires"] < time()
            or token not in _waiting
            or "_decision" in row
        ):
            raise DesktopError("该命令已处理或已过期。", 409)
        row["_decision"] = choice
        _waiting[token].set()


@contextmanager
def track(key):
    if not key:
        yield
        return
    now = time()
    with agent_trace.capture() as trace:
        with _track(key, now, trace):
            yield


@contextmanager
def _track(key, now, trace):
    with _lock:
        for old in [
            k
            for k, r in _runs.items()
            if r["state"] != "running" and now - r["finished"] > 600
        ]:
            del _runs[old]
        if key in _runs:
            raise DesktopError("运行编号重复。", 409)
        row = {"state": "running", "started": now, "events": [], "_trace": trace}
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
