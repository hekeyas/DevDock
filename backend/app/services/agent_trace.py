"""Request-local timings. Never record prompts, source, tool arguments or output."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from threading import Lock
from time import monotonic

_current = ContextVar("devdock_trace", default=None)


def token_counts(usage):
    """Only accept complete counts, never infer missing tokens from character counts."""
    if not isinstance(usage, dict):
        return None
    values = (
        usage.get("input_tokens", usage.get("prompt_tokens")),
        usage.get("output_tokens", usage.get("completion_tokens")),
    )
    if not all(type(n) is int and 0 <= n <= 10**10 for n in values):
        return None
    return {"input_tokens": values[0], "output_tokens": values[1]}


def covered_ms(steps, kinds):
    """Count the union of intervals. A delegated call can include other tools and models."""
    end = total = 0
    for s in steps:
        if s["kind"] not in kinds:
            continue
        start = s["start_ms"]
        finish = start + s["ms"]
        total += max(0, finish - max(start, end))
        end = max(end, finish)
    return total


class Trace:
    def __init__(self):
        self.lock = Lock()
        self.start = monotonic()
        self.end = None
        self.steps = []
        self.runtime = {}

    def identify(self, engine, model, effort, reused):
        with self.lock:
            if not self.runtime:
                self.runtime = dict(
                    engine=engine, model=model, effort=effort, reused=reused
                )

    def meter(self, step, usage):
        # Native usage can arrive after the dynamic tool has already returned.
        if counters := token_counts(usage):
            with self.lock:
                step.update(counters)

    def elapsed(self):
        return round(((self.end or monotonic()) - self.start) * 1000)

    def begin(self, kind, name):
        with self.lock:
            step = {
                "kind": kind,
                "name": name,
                "start_ms": self.elapsed(),
                "state": "running",
            }
            if len(self.steps) < 256:
                self.steps.append(step)
            return step

    def finish(self, step, ok, *, usage=None, exit_code=None, count=None, reason=None):
        with self.lock:
            step.update(
                ms=max(0, self.elapsed() - step["start_ms"]),
                state="ok" if ok else "error",
            )
            if counters := token_counts(usage):
                step.update(counters)
            if type(exit_code) is int:
                step["exit"] = exit_code
            if count is not None:
                step["count"] = count
            if reason:
                step["reason"] = reason

    @contextmanager
    def waiting(self):
        with self.lock:
            step = next(
                (
                    s
                    for s in reversed(self.steps)
                    if s["kind"] == "tool" and s["state"] == "running"
                ),
                None,
            )
            if step is not None:
                step["waiting_since"] = self.elapsed()
        try:
            yield
        finally:
            with self.lock:
                if step is not None:
                    step["wait_ms"] = self.elapsed() - step.pop("waiting_since")

    def close(self):
        with self.lock:
            self.end = monotonic()
            for step in self.steps:
                if step["state"] == "running":
                    step.update(
                        ms=self.elapsed() - step["start_ms"],
                        state="error",
                        reason="interrupted",
                    )

    def snapshot(self):
        with self.lock:
            now = self.elapsed()
            steps = [{"ms": now - s["start_ms"], **s} for s in self.steps]
        for s in steps:
            if "waiting_since" in s:
                s["wait_ms"] = now - s.pop("waiting_since")
                s["state"] = "waiting"
        models = [s for s in steps if s["kind"] == "model"]
        metered = [s for s in models if "input_tokens" in s]
        model_ms = covered_ms(steps, {"model"})
        wait_ms = sum(s.get("wait_ms", 0) for s in steps)
        tool_ms = covered_ms(steps, {"tool", "model"}) - model_ms - wait_ms
        return dict(
            elapsed_ms=now,
            model_ms=model_ms,
            wait_ms=wait_ms,
            tool_ms=max(0, tool_ms),
            tools=sum(s["kind"] == "tool" for s in steps),
            requests=len(models),
            metered=len(metered),
            input_tokens=sum(s["input_tokens"] for s in metered) if metered else None,
            output_tokens=sum(s["output_tokens"] for s in metered) if metered else None,
            steps=steps,
            **self.runtime,
        )


@contextmanager
def capture():
    trace = Trace()
    token = _current.set(trace)
    try:
        yield trace
    finally:
        trace.close()
        _current.reset(token)


def current():
    return _current.get()


@contextmanager
def span(kind, name):
    trace = current()
    result = {"ok": True}
    if trace is None:
        yield result
        return
    step = trace.begin(kind, name)
    try:
        yield result
    except BaseException:
        result["ok"] = False
        raise
    finally:
        trace.finish(step, **result)


def project(fn):
    """Keep completed traces with normal chat responses, including calls without HTTP."""

    @wraps(fn)
    def run(*args, **kwargs):
        trace = current()
        if trace is None:
            with capture() as trace:
                answer = fn(*args, **kwargs)
        else:
            answer = fn(*args, **kwargs)
        if "context" in answer:
            answer["context"]["trace"] = trace.snapshot()
        return answer

    return run
