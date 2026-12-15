"""Repository discovery, reviewed local execution and release lifecycle."""

import json
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import desktop
from app.db.models import Base, GitCheckout
from app.services import agent_settings, deployment, local_git, local_release
from app.services.errors import DesktopError


def example(port="48390"):
    def step(phase, name, *args):
        return dict(
            title=name,
            phase=phase,
            directory=".",
            argv=["python3", name, *args],
            source="F1:1",
        )

    return dict(
        name="Demo",
        description="test",
        mode="local",
        requirements=["Python"],
        variables=[],
        missing=[],
        steps=[
            step("install", "prepare.py"),
            step("build", "build.py"),
            step("start", "serve.py", port),
        ],
        port=port,
        health_path="/ready",
        verify="HTTP 200",
        evidence=["F1:1", "F1:99999"],
    )


class WorkspaceCase(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp).resolve()
        local_git.run_git(self.root, "init", "-qb", "main")
        (self.root / "README.md").write_text(
            "Run the dashboard on 127.0.0.1\napi_key = test-private-value\n"
        )
        (self.root / "prepare.py").write_text(
            "from pathlib import Path\nPath('stage').touch()\n"
        )
        (self.root / "build.py").write_text(
            "from pathlib import Path\nassert Path('stage').exists()\n"
        )
        (self.root / "serve.py").write_text(
            "from http.server import BaseHTTPRequestHandler,HTTPServer\n"
            "import os,sys\n"
            "from pathlib import Path\n"
            "assert not Path('.env').exists() and not Path('.git').exists()\n"
            "print(os.getenv('APP_MESSAGE','none'),flush=True)\n"
            "class H(BaseHTTPRequestHandler):\n"
            " def do_GET(self):\n"
            "  self.send_response(200 if self.path=='/ready' else 404)\n"
            "  self.end_headers()\n"
            "HTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()\n"
        )
        (self.root / ".env").write_text("not included")
        (self.root / "secrets.yaml").write_text("not included")
        (self.root / "alias").symlink_to(self.root / "README.md")
        self.w = deployment.Workspace(self.root)
        self.addCleanup(local_release.close_all)

    def plan(self, target):
        reader = deployment.SourceReader(self.w)
        reader.packet()
        return dict(
            id="a" * 32,
            version=self.w.version,
            **deployment.validate(
                dict(summary="ok", targets=[target], questions=[]), reader
            ),
        )


class DiscoveryTests(WorkspaceCase):
    def test_only_repository_readers_and_observed_lines(self):
        def fake(prompt, schema, *, tools, **kwargs):
            self.assertIn("Run the dashboard", prompt)
            self.assertNotIn("test-private-value", prompt)
            self.assertEqual(set(tools.tools), {"read_file", "list_files"})
            for path in [".env", "secrets.yaml", "alias", "../unknown"]:
                self.assertNotIn(path, self.w.files)
                self.assertIn("error", tools.dispatch("read_file", path))
            self.assertIn("serve.py", tools.dispatch("list_files", "serve"))
            target = example()
            target["steps"][0]["source"] = "F1:888"
            return dict(summary="ok", targets=[target], questions=[])

        with patch.object(deployment.agent_model, "structured", side_effect=fake):
            plan = deployment.analyze(self.w, agent_settings.Connection(), "", "")
        target = plan["targets"][0]
        self.assertIsNone(target["steps"][0]["source"])
        self.assertEqual(
            target["evidence"],
            [dict(path="README.md", line=1, text="Run the dashboard on 127.0.0.1")],
        )
        with patch.object(local_release, "port_free", return_value=True):
            self.assertIsNone(local_release.review(1, self.w, plan, 0)["ticket"])

    def test_chat_only_opens_the_review_page(self):
        for message in ["/部署", "/deploy"]:
            link = desktop.project_delivery.shortcut(message)
            self.assertEqual(link["workflow"], "deploy")
            self.assertEqual(link["changed"], [])

    def test_no_source_no_invented_plan(self):
        t = example()
        t.update(steps=[], evidence=["fake:1"])
        plan = self.plan(t)
        self.assertFalse(plan["targets"])
        self.assertTrue(plan["questions"])
        t = example()
        t["variables"] = ["DB_PASSWORD=never"]
        with self.assertRaises(DesktopError):
            self.plan(t)

    def test_nonlocal_and_unsupported_steps_stay_manual(self):
        for field, value in [
            ("mode", "server"),
            ("mode", "manual"),
            ("missing", ["unknown"]),
            ("variables", ["PATH"]),
            ("health_path", "//other"),
            ("port", "80"),
        ]:
            with self.subTest(field=field):
                plan = self.plan({**example(), field: value})
                self.assertIsNone(local_release.review(1, self.w, plan, 0)["ticket"])
        for argv in [
            [],
            ["sh", "-c", "echo x"],
            ["python3", "-c", "print(1)"],
            ["python3", "serve.py", "0.0.0.0"],
            ["./../app"],
        ]:
            target = example()
            target["steps"][-1]["argv"] = argv
            self.assertIsNone(
                local_release.review(1, self.w, self.plan(target), 0)["ticket"]
            )

    def test_source_or_confirmation_changes_require_review(self):
        plan = self.plan(example())
        with patch.object(local_release, "port_free", return_value=True):
            review = local_release.review(1, self.w, plan, 0, "48889")
            self.assertTrue(review["ticket"])
            self.assertEqual(review["steps"][-1]["argv"][-1], "48889")
            with self.assertRaises(DesktopError):
                local_release.start(1, self.w, plan, 0, review["ticket"], {})
            with self.assertRaises(DesktopError):
                local_release.start(2, self.w, plan, 0, review["ticket"], {}, "48889")
            (self.root / "README.md").write_text("revised")
            updated = deployment.Workspace(self.root)
            with self.assertRaises(DesktopError):
                local_release.start(1, updated, plan, 0, review["ticket"], {}, "48889")
            with (
                patch.object(local_release.time, "monotonic", return_value=10**15),
                self.assertRaises(DesktopError),
            ):
                local_release.start(1, self.w, plan, 0, review["ticket"], {}, "48889")

    def test_api_persists_plan_but_never_accepts_command_in_start(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        sessions = sessionmaker(engine)
        with sessions.begin() as db:
            db.add(
                GitCheckout(
                    id=6,
                    full_name="demo",
                    directory=str(self.root),
                    visibility="local",
                    status="ready",
                    message="",
                )
            )
        with (
            patch.object(desktop, "Session", sessions),
            patch.object(
                desktop.model_catalog,
                "read",
                return_value=desktop.model_catalog.Catalog(),
            ),
            patch.object(
                deployment.agent_model,
                "structured",
                return_value=dict(summary="ok", targets=[example()], questions=[]),
            ),
        ):
            data = desktop.DeploymentScan(version=self.w.version, goal="run demo")
            plan = desktop.analyze_deployment(6, data)
            self.assertEqual(desktop.current_deployment(6)["plan"]["id"], plan["id"])
            args = dict(plan_id=plan["id"], target=0, ticket="a" * 40, confirmed=True)
            with self.assertRaises(ValidationError):
                desktop.DeploymentStart(**args, argv=["other"])
            with self.assertRaises(ValidationError):
                desktop.DeploymentStart(**{**args, "confirmed": False})
            (self.root / "README.md").write_text("changed")
            self.assertTrue(desktop.current_deployment(6)["stale"])
            self.assertIsNone(desktop.current_deployment(6)["plan"])
            with self.assertRaises(DesktopError):
                desktop.check_deployment(
                    6, desktop.DeploymentChoice(plan_id=plan["id"], target=0)
                )


class ReleaseTests(WorkspaceCase):
    def port(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return str(s.getsockname()[1])

    def wait(self, states):
        for _ in range(120):
            view = local_release.status(1)
            if view["state"] in states:
                return view
            time.sleep(0.1)
        self.fail(local_release.status(1))

    def test_start_real_service_health_stop_and_clean(self):
        port = self.port()
        target = example(port)
        target["variables"] = ["APP_MESSAGE"]
        plan = self.plan(target)
        review = local_release.review(1, self.w, plan, 0)
        self.assertTrue(review["ticket"])
        with self.assertRaises(DesktopError):
            local_release.start(1, self.w, plan, 0, review["ticket"], {})
        values = {"APP_MESSAGE": "local-private-value"}
        run = local_release.start(1, self.w, plan, 0, review["ticket"], values)
        with self.assertRaises(DesktopError):
            local_release.start(1, self.w, plan, 0, review["ticket"], values)
        state = self.wait(["running", "failed"])
        self.assertEqual(state["state"], "running", state["log"])
        self.assertEqual(state["code"], 200)
        self.assertNotIn("local-private-value", json.dumps(state))
        self.assertFalse((self.root / "stage").exists())
        with self.assertRaises(DesktopError):
            local_release.stop(1, "another")
        local_release.stop(1, run["id"])
        self.wait(["stopped"])
        self.assertIsNone(local_release.probe(target))

    def test_occupied_port_and_failed_build_never_start(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            plan = self.plan(example(str(sock.getsockname()[1])))
            self.assertIsNone(local_release.review(1, self.w, plan, 0)["ticket"])
        (self.root / "build.py").write_text("raise SystemExit(3)")
        self.w = deployment.Workspace(self.root)
        plan = self.plan(example(self.port()))
        ticket = local_release.review(1, self.w, plan, 0)["ticket"]
        local_release.start(1, self.w, plan, 0, ticket, {})
        view = self.wait(["failed"])
        self.assertIsNone(view["url"])
        self.assertIn("退出码 3", view["message"])
        self.assertEqual(view["step"], 1)
