"""Exercises host authorization, graph grounding and an offline DeerFlow task."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import desktop
from app.db.models import Base, DesktopSetting
from app.services import (
    agent_progress,
    agent_sandbox,
    agent_settings,
    chat_context,
    local_git,
    map_edits,
    page_skills,
    project_agent,
    project_map,
)
from app.services.agent_graph import TaskMap
from app.services.errors import DesktopError, ToolBudgetExceeded


def report(version):
    return dict(
        manual=True,
        version=version,
        revision="f" * 32,
        purpose=dict(title="计算订单", text="按数量结算"),
        areas=[
            dict(
                id="ai:0",
                title="选择数量",
                label="选择数量",
                text="更新商品数量",
                path="quantity.py",
                line=1,
                files=["quantity.py"],
                members=[],
            ),
            dict(
                id="ai:1",
                title="结算订单",
                label="结算订单",
                text="计算合计",
                path="total.py",
                line=1,
                files=["total.py"],
                members=[],
            ),
        ],
        connections=[
            dict(
                source="ai:0",
                target="ai:1",
                type="手动关联",
                label="传入数量",
                description="按件计费",
                evidence=[dict(path="total.py", line=1)],
            )
        ],
        flow=[dict(id="ai:0"), dict(id="ai:1")],
    )


# Substitute the model transport only. The tool observations, SDK, filesystem,
# subprocesses and patch application are real. No network or model account.
def fixture_step(prompt):
    history = json.loads(prompt.split("\n", 2)[-1])
    results = [json.loads(m["content"]) for m in history if m["role"] == "tool"]

    def call(tool, arg):
        return dict(
            tool=tool, argument=arg if isinstance(arg, str) else json.dumps(arg)
        )

    n = len(results)
    if n == 0:
        step = call("plan", "检查结算关系\n按件计费\n运行订单断言")
    elif n == 1:
        step = call("graph", "结算订单")
    elif n == 2:
        assert results[-1]["links"][0]["source"] == "选择数量"
        step = call("search", "def total")
    elif n == 3:
        step = call("read_file", results[-1]["matches"][0]["path"])
    elif n == 4:
        step = call(
            "edit",
            dict(path=results[-1]["path"], find="return 0", content="return count"),
        )
    elif n in (5, 7):
        assert results[-1]["changed"] == ["total.py"]
        step = call("run", dict(argv=["python3", "verify.py"]))
    elif n == 6:
        assert results[-1]["exit"] == 1 and "unit price is 2" in results[-1]["output"]
        step = call(
            "edit",
            dict(path="total.py", find="return count", content="return count * 2"),
        )
    else:
        assert results[-1]["exit"] == 0 and "verified" in results[-1]["output"]
        step = dict(
            final=dict(
                reply="订单断言通过",
                citations=["E1"],
                workflow="none",
                commit_message="fix: 按件计费",
                edits=[],
            )
        )
    return {"step": step}


class FixtureAPI(BaseHTTPRequestHandler):
    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        step = fixture_step(payload["messages"][-1]["content"])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(
            json.dumps(
                {"choices": [{"message": {"content": json.dumps(step)}}]}
            ).encode()
        )

    def log_message(self, *args):
        pass


class ProjectTaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.tmp / "checkout"
        self.root.mkdir()
        local_git.run_git(self.root, "init", "-qb", "main")
        (self.root / "total.py").write_text("def total(count): return 0\n")
        (self.root / "quantity.py").write_text("count = 3\n")
        (self.root / "verify.py").write_text(
            "from total import total\nfrom quantity import count\n"
            "assert total(count) == 6, 'unit price is 2'\nprint('verified')\n"
        )
        (self.root / ".env").write_text("excluded\n")
        (self.root / ".gitignore").write_text("cache.txt\n")
        (self.root / "cache.txt").write_text("excluded\n")
        (self.root / "alias").symlink_to(self.root / ".env")
        self.connection = agent_settings.Connection(
            provider="codex", model="offline-fixture"
        )
        self.index = project_map.build(self.root)
        self.map = TaskMap(self.index, report(self.index["version"]))

    def ask(self, respond=None, **kwargs):
        if respond:
            self.enterContext(
                patch.object(project_agent, "structured", side_effect=respond)
            )
        return project_agent.ask(
            self.root,
            "检查结算订单",
            [],
            task_map=self.map,
            connection=self.connection,
            suggest_memory=False,
            **kwargs,
        )

    def test_graph_lookup_selection_and_stale_evidence(self):
        match = self.map.lookup("帮我检查结算订单")
        self.assertEqual(match["tasks"][0]["files"], ["total.py"])
        self.assertEqual(match["links"][0]["source"], "选择数量")
        self.assertTrue(match["links"][0]["evidence"])
        focused = TaskMap(self.index, report(self.index["version"]), feature="ai:0")
        self.assertEqual(
            focused.lookup("结算订单", initial=True)["tasks"][0]["id"], "ai:0"
        )
        old = TaskMap(self.index, map_edits.present(report("obsolete"), self.index))
        stale = old.lookup("ai:1")
        self.assertTrue(stale["stale"])
        self.assertEqual(stale["tasks"][0]["files"], [])
        self.assertFalse(stale["links"][0]["evidence"])
        self.assertTrue(TaskMap(self.index).lookup("total.py")["symbols"])

    def test_saved_map_enters_normal_requests_and_rejects_old_selection(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        session = sessionmaker(engine)
        self.enterContext(patch.object(desktop, "Session", session))
        local_git.run_git(
            self.root,
            "remote",
            "add",
            "origin",
            "https://github.com/example/orders.git",
        )
        repo = desktop.import_checkout(desktop.ImportRequest(directory=str(self.root)))[
            "id"
        ]
        skill = page_skills.load(f"/local/{repo}/agent")
        with session.begin() as db:
            db.add(
                DesktopSetting(
                    name=map_edits.name(repo, self.root, ""),
                    value=json.dumps(report(self.index["version"])),
                )
            )
        self.enterContext(
            patch.object(desktop.model_catalog, "read")
        ).return_value.connection.return_value = self.connection
        self.enterContext(
            patch.object(
                project_agent, "structured", return_value={"reply": "ok", "edits": []}
            )
        )
        data = desktop.PageAgentRequest(
            message="结算订单", page=skill.path, version=skill.version
        )
        with patch.object(project_agent, "structured", side_effect=AssertionError):
            preview = desktop.retrieve_sources(repo, data)
        self.assertEqual(preview["hits"][0]["path"], "total.py")
        self.assertNotIn("snippet", preview["hits"][0])
        normal = desktop.project_request(repo, data)
        self.assertEqual(normal["context"]["retrieval"]["hits"], preview["hits"])
        self.assertEqual(normal["context"]["map"]["source"], "用户图谱")
        data.source_page = f"/local/{repo}/map"
        data.graph_version = self.index["version"]
        data.graph_feature = "ai:0"
        data.graph_revision = "f" * 32
        self.assertEqual(
            desktop.retrieve_sources(repo, data)["hits"][0]["path"], "quantity.py"
        )
        focused = desktop.project_request(repo, data)
        self.assertEqual(focused["files"], ["quantity.py"])
        data.graph_revision = "b" * 32
        with self.assertRaises(DesktopError) as invalid:
            desktop.retrieve_sources(repo, data)
        self.assertEqual(invalid.exception.status, 409)
        with self.assertRaises(DesktopError) as error:
            desktop.project_request(repo, data)
        self.assertEqual(error.exception.status, 409)

    def test_agent_receives_evidence_but_cannot_edit_without_full_read(self):
        def investigate(prompt, *args, tools, **kw):
            self.assertIn("def total(count)", prompt)
            tools.dispatch("plan", "核对结算")
            change = json.dumps(dict(path="total.py", content="draft"))
            self.assertIn("error", tools.dispatch("edit", change))
            first = tools.dispatch("retrieve", "verified")
            self.assertIn("verified", first[0]["snippet"])
            tools.dispatch("read_file", "total.py")
            tools.dispatch("edit", change)
            self.assertNotIn(
                "total.py", [r["path"] for r in tools.dispatch("retrieve", "total")]
            )
            self.assertIn("error", tools.dispatch("retrieve", "total"))
            return {"reply": "ok", "edits": [], "citations": [first[0]["id"], "E999"]}

        response = self.ask(investigate)
        result = response["context"]["retrieval"]
        self.assertEqual(result["rounds"], 3)
        self.assertEqual(
            [r["path"] for r in result["hits"] if r["cited"]], ["verify.py"]
        )
        self.assertNotIn("snippet", str(result))

    def test_read_only_no_execution_or_drafts(self):
        def investigate(prompt, *args, tools, **kw):
            self.assertNotIn("edit", tools.tools)
            self.assertNotIn("run", tools.tools)
            self.assertIn("传入数量", prompt)
            self.assertEqual(tools.dispatch("search", "excluded")["matches"], [])
            return {"reply": "ok"}

        self.ask(investigate, read_only=True)

    def test_draft_preconditions_and_missing_isolation(self):
        def propose(prompt, *args, tools, **kw):
            self.assertNotIn("run", tools.tools)

            def change(path):
                return tools.dispatch(
                    "edit", json.dumps(dict(path=path, content="new"))
                )

            self.assertIn("error", change("new.txt"))
            tools.dispatch("plan", "新增说明并核对")
            for path in (
                "total.py",
                "cache.txt",
                "alias",
                ".env",
                "../other",
                ".git/config",
            ):
                self.assertIn("error", change(path))
            self.assertEqual(change("new.txt")["changed"], ["new.txt"])
            self.assertEqual(tools.dispatch("read_file", "new.txt")["content"], "new")
            self.assertEqual(
                tools.dispatch("search", "new")["matches"][0]["path"], "new.txt"
            )
            return {"reply": "ok", "edits": []}

        with patch.object(agent_sandbox, "backend", return_value=None):
            result = self.ask(propose)
        self.assertEqual(result["changed"], ["new.txt"])
        self.assertFalse(result["context"]["task"]["current"])
        self.assertFalse((self.root / "new.txt").exists())

    def test_budget_preserves_recoverable_draft(self):
        def propose(prompt, *args, tools, **kw):
            tools.dispatch("plan", "保存说明")
            tools.dispatch("edit", json.dumps(dict(path="docs.txt", content="draft")))
            raise ToolBudgetExceeded()

        result = self.ask(propose)
        self.assertIn("尚未完成", result["reply"])
        self.assertFalse(result["context"]["task"]["current"])
        self.assertEqual(result["changed"], ["docs.txt"])
        self.assertFalse((self.root / "docs.txt").exists())

    def test_once_grant_is_consumed_and_revised_draft_is_unverified(self):
        def propose(prompt, *args, tools, **kw):
            tools.dispatch("plan", "检查数量")
            cmd = json.dumps(dict(argv=["example"]))
            self.assertIn(
                "error",
                tools.dispatch("run", json.dumps(dict(argv=["example"], cwd="../"))),
            )
            self.assertTrue(tools.dispatch("run", cmd)["ok"])
            self.assertIn("error", tools.dispatch("run", cmd))
            self.assertIn("error", tools.dispatch("run", cmd))
            return {
                "reply": "ok",
                "edits": [dict(path="added", operation="create", content="1")],
            }

        with (
            patch.object(agent_sandbox, "backend", return_value="mock"),
            patch.object(
                agent_progress, "approval", side_effect=["once", "deny"]
            ) as grants,
            patch.object(
                agent_sandbox,
                "run",
                return_value=dict(
                    ok=True, exit=0, timeout=False, seconds=1, output="private"
                ),
            ) as run,
        ):
            task = self.ask(propose)["context"]["task"]
        self.assertEqual(grants.call_count, 2)
        run.assert_called_once()
        self.assertNotIn("private", json.dumps(task))
        self.assertTrue(task["declined"])
        self.assertFalse(task["current"])

    def test_approval_is_bound_to_one_run_and_request(self):
        key = str(uuid4())
        self.assertEqual(agent_progress.approval("demo", ".", 1), "deny")

        def ask():
            with agent_progress.track(key):
                return agent_progress.approval("demo", ".", 3)

        with ThreadPoolExecutor(1) as executor:
            result = executor.submit(ask)
            for _ in range(100):
                pending = (agent_progress.status(key) or {}).get("pending")
                if pending:
                    break
                time.sleep(0.01)
            self.assertIsNotNone(pending)
            msg = desktop.RunDecision(token=pending["id"], choice="once")
            with self.assertRaises(DesktopError):
                desktop.decide_command(str(uuid4()), msg)
            desktop.decide_command(key, msg)
            self.assertEqual(result.result(), "once")
            with self.assertRaises(DesktopError):
                desktop.decide_command(key, msg)
        with agent_progress.track(str(uuid4())):
            self.assertEqual(agent_progress.approval("demo", ".", 0.01), "deny")

    @unittest.skipUnless(agent_sandbox.backend(), "requires OS command isolation")
    def test_real_sdk_corrects_failure_without_mutating_worktree(self):
        api = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), FixtureAPI))
        thread = Thread(target=api.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(api.shutdown)
        self.connection = agent_settings.Connection(
            provider="api",
            model="offline-fixture",
            base_url=f"http://127.0.0.1:{api.server_port}",
        )
        with patch.object(agent_progress, "approval", return_value="task") as grant:
            answer = self.ask()
        grant.assert_called_once()
        trace = answer["context"]["trace"]
        self.assertEqual(trace["engine"], "deerflow")
        self.assertEqual(trace["requests"], 9)
        self.assertEqual(trace["metered"], 0)
        self.assertEqual(trace["tools"], 8)
        self.assertEqual(
            [s["exit"] for s in trace["steps"] if s["name"] == "run"], [1, 0]
        )
        task = answer["context"]["task"]
        self.assertEqual([c["exit"] for c in task["commands"]], [1, 0])
        self.assertTrue(task["current"])
        history = "\n".join(chat_context.command_history(answer))
        self.assertIn("退出码 1", history)
        self.assertIn("退出码 0", history)
        self.assertNotIn("unit price is 2", history)
        self.assertEqual(answer["changed"], ["total.py"])
        self.assertIn("return 0", (self.root / "total.py").read_text())
        project_agent.apply(self.root, answer["proposal"])
        self.assertIn("count * 2", (self.root / "total.py").read_text())

    @unittest.skipUnless(agent_sandbox.backend(), "requires OS command isolation")
    def test_real_command_runs_in_disposable_copy(self):
        original = self.root / "total.py"
        script = (
            "import pathlib, os\n"
            "p=pathlib.Path('total.py')\n"
            "assert p.read_text()=='draft'\n"
            "assert not pathlib.Path('.env').exists()\n"
            "assert 'DEVDOCK_TEST_ENV' not in os.environ\n"
            "p.write_text('discard me')\n"
            f"try: pathlib.Path({str(original)!r}).read_text()\n"
            "except OSError: print('isolated')\n"
            "else: raise AssertionError()"
        )
        with patch.dict(os.environ, {"DEVDOCK_TEST_ENV": "not inherited"}):
            res = agent_sandbox.run(
                self.root,
                ["total.py", ".env"],
                {"total.py": "draft"},
                {},
                ".",
                ["python3", "-c", script],
                10,
            )
        self.assertTrue(res["ok"], res["output"])
        self.assertIn("isolated", res["output"])
        self.assertIn("return 0", original.read_text())
