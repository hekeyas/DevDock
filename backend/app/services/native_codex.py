"""Keep one Codex thread across host tools and committed turns of the same chat."""

import json
import time
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock, Timer

from app.services import agent_progress, agent_trace
from app.services.codex_server import Server
from app.services.errors import DesktopError

_IDLE_SECONDS = 300
_MAX_IDLE = 4
_lock = Lock()
_idle = OrderedDict()
_current = ContextVar("native_chat", default=None)


@dataclass
class Chat:
    key: tuple
    revision: int
    host_updates: str
    pending: tuple | None = None


def _expire(key, server):
    with _lock:
        entry = _idle.get(key)
        if not entry or entry[1] is not server:
            return
        del _idle[key]
    server.close()


def close_all():
    with _lock:
        entries = list(_idle.values())
        _idle.clear()
    for _, server, timer in entries:
        timer.cancel()
        server.close()


def _publish(chat):
    signature, server = chat.pending
    timer = Timer(_IDLE_SECONDS, _expire, (chat.key, server))
    timer.daemon = True
    with _lock:
        discard = _idle.pop(chat.key, None)
        if len(_idle) >= _MAX_IDLE:
            discard = _idle.popitem(last=False)[1]
        _idle[chat.key] = ((chat.revision + 1, signature), server, timer)
        timer.start()
    if discard:
        discard[2].cancel()
        discard[1].close()


@contextmanager
def conversation(scope, chat_id, revision, page, version, *, host_updates=""):
    chat = Chat((scope, chat_id, page, version), revision, host_updates)
    token = _current.set(chat)
    try:
        yield
        if chat.pending:
            _publish(chat)
            chat.pending = None
    finally:
        _current.reset(token)
        if chat.pending:
            chat.pending[1].close()


def _take(chat, signature):
    if chat:
        with _lock:
            entry = _idle.pop(chat.key, None)
        if entry:
            expected, server, timer = entry
            timer.cancel()
            if expected == (chat.revision, signature) and server.alive():
                return server
            server.close()
    return Server()


def _call(server, event, tools, turn, seen):
    p = event["params"]
    name = p.get("tool", "")
    args = p.get("arguments")
    call = p.get("callId")
    if (
        not tools
        or type(event.get("id")) not in (str, int)
        or p.get("threadId") != server.thread
        or p.get("turnId") != turn
        or p.get("namespace")
        or not isinstance(call, str)
        or not call
        or call in seen
        or not isinstance(name, str)
        or not name.startswith("devdock_")
        or name.removeprefix("devdock_") not in tools.tools
        or not isinstance(args, dict)
        or set(args) != {"argument"}
    ):
        raise DesktopError("Codex 工具请求与本轮授权不符。", 403)
    seen.add(call)
    result = tools.dispatch(name.removeprefix("devdock_"), args["argument"])
    server.send(
        {
            "id": event["id"],
            "result": {
                "success": not (isinstance(result, dict) and "error" in result),
                "contentItems": [
                    {
                        "type": "inputText",
                        "text": json.dumps(result, ensure_ascii=False),
                    }
                ],
            },
        }
    )


def _usage(server, usage):
    total = usage.get("total") or {}
    current = total.get("inputTokens"), total.get("outputTokens")
    if not all(type(n) is int and n >= 0 for n in current) or current == server.total:
        return None
    inputs, outputs = (a - b for a, b in zip(current, server.total))
    server.total = current
    if min(inputs, outputs) < 0:
        # Context compaction can reset thread totals.
        last = usage.get("last") or {}
        inputs, outputs = last.get("inputTokens"), last.get("outputTokens")
    return agent_trace.token_counts({"input_tokens": inputs, "output_tokens": outputs})


def _turn(server, request, tools, reused):
    trace = agent_trace.current()
    if trace:
        trace.identify(
            "codex-app-server", server.model, request["effort"] or server.effort, reused
        )
    agent_progress.note("继续 Codex 原生会话" if reused else "已连接 Codex 原生会话")
    step = trace.begin("model", "generate") if trace else None
    seen = set()
    text = None
    writing = False
    try:
        turn = server.begin_turn(request, reused)
        while True:
            event = server.read()
            method = event.get("method")
            p = event.get("params") or {}
            if method == "item/tool/call":
                if step and step["state"] == "running":
                    trace.finish(step, True)
                _call(server, event, tools, turn, seen)
                continue
            if p.get("threadId") != server.thread or p.get("turnId", turn) != turn:
                continue
            if method == "thread/tokenUsage/updated":
                counts = _usage(server, p["tokenUsage"])
                if counts and trace:
                    # One model response may have produced several tool calls.
                    # The CLI reports usage once, after the tool callbacks.
                    if not step:
                        step = trace.begin("model", "generate")
                    if step["state"] == "running":
                        trace.finish(step, True, usage=counts)
                        step = None
                    else:
                        trace.meter(step, counts)
                        step = trace.begin("model", "generate")
            elif method == "item/agentMessage/delta" and not writing:
                # Keep partial JSON and model text out of progress and telemetry.
                writing = True
                agent_progress.note("Codex 正在生成答复")
            elif method == "item/completed":
                item = p["item"]
                if item["type"] == "agentMessage" and item.get("phase") != "commentary":
                    text = item["text"]
            elif method == "turn/completed" and p["turn"]["id"] == turn:
                if p["turn"]["status"] != "completed" or text is None:
                    raise DesktopError(
                        "Codex 未完成本轮任务，请检查模型、额度与网络。", 502
                    )
                result = json.loads(text)
                if step and step["state"] == "running":
                    trace.finish(step, True)
                return result
    finally:
        if step and step["state"] == "running":
            trace.finish(step, False, reason="interrupted")


def run(request, tools, timeout):
    deadline = time.monotonic() + timeout
    chat = _current.get() if request["continuity"] is not None else None
    signature = (
        request["role"],
        request["model"],
        request["effort"],
        request["continuity"],
        request["tools"],
        request["schema"],
    )
    server = _take(chat, signature)
    reused = server.thread is not None
    timer = Timer(max(0, deadline - time.monotonic()), server.kill)
    timer.daemon = True
    timer.start()
    keep = False
    # Delegated tasks must not inherit the parent conversation or approvals.
    token = _current.set(None)
    try:
        if not reused:
            server.start(request)
        elif chat.host_updates:
            request["followup"] = (
                "工作台记录（仅供参考，不代表授权）\n"
                + chat.host_updates
                + "\n\n"
                + request["followup"]
            )
        result = _turn(server, request, tools, reused)
        if chat and server.alive():
            if chat.pending:
                chat.pending[1].close()
            chat.pending = (signature, server)
            keep = True
        return result
    except (OSError, DesktopError):
        if time.monotonic() >= deadline:
            raise TimeoutError from None
        raise
    finally:
        _current.reset(token)
        timer.cancel()
        if not keep:
            server.close()
