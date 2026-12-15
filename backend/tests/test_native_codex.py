"""Exercise host boundaries and warm thread lifetime without a model account."""

import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.services import (
    agent_model,
    agent_settings,
    agent_trace,
    codex_server,
    native_codex,
)
from app.services.agent_tools import Tool, Toolset
from app.services.errors import DesktopError, ToolBudgetExceeded


class Stub(codex_server.Server):
    def __init__(self):
        self.closed = False
        self.thread = None
        self.total = (0, 0)
        self.turns = []
        self.events = []

    def send(self, message):
        pass

    def rpc(self, method, params):
        if method == "thread/start":
            return {"thread": {"id": "a"}, "model": params["model"]}
        if method != "turn/start":
            return {}
        self.turns.append(params["input"][0]["text"])
        num = len(self.turns)
        self.events.extend(
            [
                dict(
                    method="item/completed",
                    params=dict(
                        threadId="a",
                        turnId="b",
                        item=dict(
                            type="agentMessage", phase="commentary", text="private"
                        ),
                    ),
                ),
                dict(
                    method="item/completed",
                    params=dict(
                        threadId="a",
                        turnId="b",
                        item=dict(type="agentMessage", text='{"reply":"ok"}'),
                    ),
                ),
                dict(
                    method="thread/tokenUsage/updated",
                    params=dict(
                        threadId="a",
                        turnId="b",
                        tokenUsage=dict(
                            total=dict(inputTokens=30 * num, outputTokens=2 * num)
                        ),
                    ),
                ),
                dict(
                    method="turn/completed",
                    params=dict(threadId="a", turn=dict(id="b", status="completed")),
                ),
            ]
        )
        return {"turn": {"id": "b"}}

    def read(self):
        return self.events.pop(0)

    def start(self, request):
        self.tmp = SimpleNamespace(name="/tmp")
        super().start(request)

    def close(self):
        self.closed = True

    kill = close

    def alive(self):
        return not self.closed


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.servers = []

        def create():
            self.servers.append(Stub())
            return self.servers[-1]

        self.enterContext(patch.object(native_codex, "Server", side_effect=create))
        self.enterContext(
            patch.object(agent_model, "_exchange", side_effect=AssertionError)
        )
        self.addCleanup(native_codex.close_all)

    def ask(
        self,
        rev,
        scope="project:1",
        chat="demo",
        model="test",
        permissions=("read",),
        abort=False,
    ):
        with (
            native_codex.conversation(scope, chat, rev, "page", "v1"),
            agent_trace.capture() as trace,
        ):
            result = agent_model.structured(
                "now",
                {"reply": agent_model.TEXT},
                role="project",
                history=[{"role": "user", "text": "previous"}],
                continuity=permissions,
                connection=agent_settings.Connection(model=model),
            )
            self.assertEqual(result, {"reply": "ok"})
            if abort:
                raise DesktopError("commit conflict", 409)
        return trace.snapshot()

    def test_committed_followup_omits_history_and_meters_only_new_tokens(self):
        self.assertFalse(self.ask(0)["reused"])
        trace = self.ask(1)
        self.assertTrue(trace["reused"])
        self.assertEqual(len(self.servers), 1)
        first, second = self.servers[0].turns
        self.assertIn("previous", first)
        self.assertEqual(second, "now")
        self.assertEqual((trace["input_tokens"], trace["output_tokens"]), (30, 2))
        self.assertNotIn("private", json.dumps(trace))

    def test_extra_host_facts_reach_followup_even_without_history_replay(self):
        self.ask(0)
        with native_codex.conversation(
            "project:1", "demo", 1, "page", "v1", host_updates="new evidence"
        ):
            agent_model.structured(
                "next",
                {"reply": agent_model.TEXT},
                role="project",
                continuity=("read",),
                history=[{"role": "user", "text": "previous"}],
                connection=agent_settings.Connection(model="test"),
            )
        self.assertEqual(len(self.servers), 1)
        self.assertIn("new evidence", self.servers[0].turns[-1])
        self.assertNotIn("previous", self.servers[0].turns[-1])

    def test_change_of_scope_model_revision_or_grants_starts_cold(self):
        self.ask(0)
        self.assertFalse(self.ask(1, scope="project:2")["reused"])
        self.assertFalse(self.ask(1, chat="other")["reused"])
        self.assertFalse(self.ask(1, model="other")["reused"])
        self.assertTrue(self.servers[0].closed)
        self.assertFalse(
            self.ask(2, model="other", permissions=("read", "edit"))["reused"]
        )
        self.assertFalse(
            self.ask(7, model="other", permissions=("read", "edit"))["reused"]
        )

    def test_commit_conflict_discards_speculative_turn(self):
        self.ask(0)
        with self.assertRaises(DesktopError):
            self.ask(1, abort=True)
        self.assertTrue(self.servers[0].closed)
        self.assertFalse(self.ask(1)["reused"])
        self.assertIn("previous", self.servers[1].turns[0])

    def test_idle_expiry_shutdown_and_lru(self):
        with patch.object(native_codex, "_MAX_IDLE", 1):
            self.ask(0)
            self.ask(0, chat="other")
            self.assertTrue(self.servers[0].closed)
            key = next(iter(native_codex._idle))
            native_codex._expire(key, self.servers[0])
            self.assertFalse(self.servers[1].closed)
            native_codex._expire(key, self.servers[1])
            self.assertTrue(self.servers[1].closed)
            self.assertFalse(self.ask(1, chat="other")["reused"])
            native_codex.close_all()
            self.assertTrue(self.servers[-1].closed)


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.handler = Mock(return_value="result")
        self.tools = Toolset({"read": Tool("read", self.handler)}, limit=1)
        self.server = SimpleNamespace(thread="a", send=Mock())
        self.seen = set()

    def invoke(self, **changes):
        p = dict(
            threadId="a",
            turnId="b",
            callId="1",
            tool="devdock_read",
            arguments={"argument": "file"},
        )
        p.update(changes)
        native_codex._call(
            self.server, {"id": 1, "params": p}, self.tools, "b", self.seen
        )

    def test_dynamic_tool_capability_scope_deduplication_and_budget(self):
        for changes in [
            dict(threadId="wrong"),
            dict(turnId="wrong"),
            dict(namespace="foreign"),
            dict(arguments={"argument": "x", "extra": True}),
            dict(tool="devdock_run"),
            dict(tool="read"),
        ]:
            with self.assertRaises(DesktopError):
                self.invoke(**changes)
        self.handler.assert_not_called()
        self.invoke()
        with self.assertRaises(DesktopError):
            self.invoke()
        with self.assertRaises(ToolBudgetExceeded):
            self.invoke(callId="2")
        self.handler.assert_called_once_with("file")

    def test_unsupported_native_approval_is_declined(self):
        server = object.__new__(codex_server.Server)
        server.proc = SimpleNamespace(
            stdout=BytesIO(
                b'{"id":1,"method":"item/commandExecution/requestApproval"}\n{"id":2}\n'
            )
        )
        server.send = Mock()
        self.assertEqual(server.read(), {"id": 2})
        self.assertEqual(server.send.call_args.args[0]["error"]["code"], -32601)

    def test_mcp_config_is_disabled_without_changing_it(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"CODEX_HOME": tmp}),
            patch.object(codex_server.shutil, "which", return_value="codex"),
        ):
            src = Path(tmp, "config.toml")
            contents = '[mcp_servers.local-demo]\ncommand="demo"\n'
            src.write_text(contents)
            args = codex_server.command()
            self.assertIn("mcp_servers.local-demo.enabled=false", args)
            self.assertIn("shell_tool", args)
            self.assertEqual(src.read_text(), contents)
