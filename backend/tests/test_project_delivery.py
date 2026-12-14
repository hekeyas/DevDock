import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import desktop
from app.db.models import Base
from app.services import (
    chat_context,
    local_git,
    page_skills,
    project_agent,
    project_checks,
)
from app.services.errors import DesktopError


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.tmp / "工作区"
        self.root.mkdir()
        self.git("init", "-qb", "feature/blog")
        self.git("config", "user.name", "DevDock")
        self.git("config", "user.email", "devdock@example.invalid")
        self.git("remote", "add", "origin", "https://github.com/example/blog.git")
        (self.root / "hello.py").write_text("message = 'hello'\n")
        (self.root / "notes").write_text("one\n")
        (self.root / ".gitignore").write_text("ignored\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        self.remote = self.tmp / "origin.git"
        self.git("init", "--bare", "-q", str(self.remote))
        self.calls = []
        original = local_git.run_git

        def git(root, *args, network=False, **kwargs):
            if network:
                # Replace only the transport. Exercise real Git push/refspecs, offline.
                self.assertIn("push", args)
                url = "https://github.com/example/blog.git"
                self.assertIn(url, args)
                self.calls.append(args)
                args = tuple(str(self.remote) if x == url else x for x in args)
            return original(root, *args, **kwargs)

        self.enterContext(patch.object(local_git, "run_git", git))
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        for module in (desktop, chat_context):
            self.enterContext(patch.object(module, "Session", self.sessions))
        row = desktop.import_checkout(desktop.ImportRequest(directory=str(self.root)))
        self.repo = row["id"]
        self.scope = f"project:{self.repo}"
        self.skill = page_skills.load(f"/local/{self.repo}/agent")
        with self.sessions.begin() as db:
            self.chat_id = chat_context.create(db, self.scope)["id"]
        self.position = 0

    def git(self, *args):
        return local_git.run_git(self.root, *args).stdout.strip()

    def ask(self, message):
        data = desktop.PageAgentRequest(
            chat_id=self.chat_id,
            revision=self.position,
            message=message,
            version=self.skill.version,
            page=self.skill.path,
        )
        result = desktop.project_request(self.repo, data)
        self.position += 1
        return result

    def act(self, action="review", plan=None, **fields):
        if plan is not None:
            fields = dict(
                {
                    "selected": plan["selected"],
                    "snapshot": plan["snapshot"],
                    "confirmed": True,
                },
                **fields,
            )
        return desktop.deliver(
            self.repo,
            desktop.DeliveryRequest(
                chat_id=self.chat_id,
                position=self.position,
                version=self.skill.version,
                action=action,
                **fields,
            ),
        )

    def test_patch_to_test_commit_push_with_existing_changes(self):
        (self.root / "notes").write_text("staged\n")
        self.git("add", "notes")
        (self.root / "notes").write_text("not staged\n")
        for path in ("ignored", ".env", "node_modules/a", "dist/file"):
            (self.root / path).parent.mkdir(exist_ok=True)
            (self.root / path).write_text("unrelated\n")
        test = "import unittest\nfrom hello import message\nclass Test(unittest.TestCase):\n def test_value(self): self.assertEqual(message, 'hi')\n"
        (self.root / "tests").mkdir()
        (self.root / "tests/test_value.py").write_text(test)
        answer = {
            "edits": [
                {"path": "hello.py", "operation": "edit", "content": "message = 'hi'\n"}
            ],
            "reply": "先核对补丁。",
            "workflow": "commit_push",
            "commit_message": "fix: 问候语",
        }

        def respond(*args, tools, **kwargs):
            tools.dispatch("read_file", "hello.py")
            return answer

        with (
            patch.object(project_agent, "structured", respond),
            patch.object(desktop.model_catalog, "read"),
        ):
            proposal = self.ask("改为 hi，运行测试并提交推送")
        self.assertEqual(proposal["workflow"], "commit_push")
        with self.assertRaises(DesktopError):
            self.act()
        desktop.apply_proposal(
            self.repo,
            desktop.ApplyRequest(
                chat_id=self.chat_id,
                position=1,
                proposal=proposal["proposal"],
                version=self.skill.version,
            ),
        )
        self.ask("/test")
        plan = self.act()
        self.assertEqual(plan["selected"], ["hello.py"])
        self.assertEqual(plan["message"], "fix: 问候语")
        self.assertEqual(plan["added"], 1)
        self.assertEqual(
            {f["path"] for f in plan["files"]},
            {"hello.py", "notes", "tests/test_value.py"},
        )
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "notes")
        check = self.act("check", plan, check_id=plan["checks"][0]["id"])
        self.assertEqual(check["check"]["status"], "通过", check)
        self.assertFalse(self.calls)
        plan = self.act()
        done = self.act("commit_push", plan, message=plan["message"])
        self.assertTrue(done["pushed"], done)
        self.assertEqual(
            self.git("show", "--format=", "--name-only", "HEAD"), "hello.py"
        )
        self.assertEqual(self.git("show", ":notes"), "staged")
        self.assertEqual((self.root / "notes").read_text(), "not staged\n")
        self.assertEqual(
            self.git(
                "--git-dir", str(self.remote), "rev-parse", "refs/heads/feature/blog"
            ),
            done["sha"],
        )
        self.assertEqual(self.act()["ahead"], 0)
        with self.sessions() as db:
            answer = chat_context.turns(db, self.scope, self.chat_id)["turns"][-1][
                "result"
            ]
            self.assertIn("通过", answer["reports"][0])
            self.assertIn(done["sha"][:10], answer["reports"][-1])
        with self.assertRaises(DesktopError):
            self.act("commit_push", plan, message="重复")
        self.assertEqual(len(self.calls), 1)

    def test_partial_success_retry_only_and_remote_changes(self):
        self.ask("/commit")
        (self.root / "hello.py").unlink()
        (self.root / "新 文件.py").write_text("hi\n")
        plan = self.act(selected=["hello.py", "新 文件.py"])
        with patch(
            "app.services.project_delivery._push", side_effect=DesktopError("未登录")
        ):
            done = self.act("commit_push", plan, message="move")
        self.assertFalse(done["pushed"])
        self.assertIn("已保留", done["warning"])
        self.assertFalse(self.git("status", "--porcelain"))
        plan = self.act()
        self.git(
            "remote",
            "set-url",
            "--push",
            "origin",
            "https://github.com/example/wrong.git",
        )
        with self.assertRaises(DesktopError):
            self.act("push", plan)
        self.assertFalse(self.calls)
        self.git("config", "--unset", "remote.origin.pushurl")
        pushed = self.act("push", self.act())
        self.assertEqual(pushed["sha"], done["sha"])
        self.assertTrue(pushed["pushed"])
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "2")

    def test_reject_stale_state_paths_and_unconfirmed_operations(self):
        self.ask("/commit")
        (self.root / "notes").write_text("one more")
        self.assertFalse(self.act()["selected"])
        (self.root / "link").symlink_to(self.root / "notes")
        for path in ("link", "../x", ".git/config", ".env", ":(glob)*", "missing"):
            with self.assertRaises(DesktopError):
                self.act(selected=[path])
        plan = self.act(selected=["notes"])
        with self.assertRaises(DesktopError):
            self.act("commit", plan, message="no", confirmed=False)
        (self.root / "notes").write_text("changed")
        with self.assertRaises(DesktopError):
            self.act("commit", plan, message="no")
        plan = self.act(selected=["notes"])
        self.git("checkout", "-qb", "other")
        with self.assertRaises(DesktopError):
            self.act("commit", plan, message="no")
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")
        self.assertFalse(self.calls)

    def test_fixed_commands_only_failure_timeout_and_manifest_change(self):
        self.ask("/test")
        package = self.root / "package.json"
        package.write_text(
            json.dumps({"scripts": {"test": "echo hello", "deploy": "echo no"}})
        )
        plan = self.act()
        self.assertEqual([c["command"] for c in plan["checks"]], ["npm run test"])
        with self.assertRaises(DesktopError):
            self.act("check", plan, check_id="npm run deploy")
        package.write_text(json.dumps({"scripts": {"test": "echo changed"}}))
        with self.assertRaises(DesktopError):
            self.act("check", plan, check_id=plan["checks"][0]["id"])
        (self.root / "tests").mkdir()
        test = self.root / "tests/test_x.py"
        test.write_text("raise RuntimeError('fixture error')\n")
        plan = self.act()
        check_id = next(c["id"] for c in plan["checks"] if "unittest" in c["command"])
        failed = self.act("check", plan, check_id=check_id)
        self.assertEqual(failed["check"]["status"], "失败")
        self.assertIn("fixture error", failed["check"]["output"])
        test.write_text("import time\ntime.sleep(5)\n")
        with patch.object(project_checks, "TIMEOUT", 0.1):
            timed = self.act("check", self.act(), check_id=check_id)
        self.assertEqual(timed["check"]["status"], "超时")
        self.assertFalse(self.calls)

    def test_no_model_or_remote_needed_for_local_commit(self):
        self.git("remote", "remove", "origin")
        with patch.object(project_agent, "structured", side_effect=AssertionError):
            self.ask("/测试与提交")
        (self.root / "notes").write_text("changed\n")
        plan = self.act(selected=["notes"])
        self.assertIsNone(plan["remote"])
        with self.assertRaises(DesktopError):
            self.act("commit_push", plan, message="local only")
        done = self.act("commit", plan, message="local only")
        self.assertEqual(self.git("rev-parse", "HEAD"), done["sha"])
        self.assertEqual(self.git("log", "-1", "--format=%s"), "local only")
        self.assertFalse(done["pushed"])
        self.assertFalse(self.calls)

    def test_push_does_not_replace_divergent_history(self):
        self.ask("/push")
        self.act("push", self.act())
        other = self.tmp / "worktree"
        self.git("clone", "-b", "feature/blog", str(self.remote), str(other))
        local_git.run_git(
            other,
            "-c",
            "user.name=Other",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-m",
            "remote change",
        )
        local_git.run_git(other, "push", "origin", "feature/blog")
        other_sha = local_git.run_git(other, "rev-parse", "HEAD").stdout.strip()
        (self.root / "notes").write_text("changed on current branch\n")
        done = self.act(
            "commit_push", self.act(selected=["notes"]), message="local change"
        )
        self.assertFalse(done["pushed"])
        self.assertIn("远端拒绝", done["warning"])
        self.assertEqual(
            self.git(
                "--git-dir", str(self.remote), "rev-parse", "refs/heads/feature/blog"
            ),
            other_sha,
        )
        self.assertEqual(self.git("rev-parse", "HEAD"), done["sha"])

    def test_wrong_scope_version_and_partial_stage_are_refused(self):
        self.ask("/deliver")
        (self.root / "notes").write_text("partial\n")
        self.git("add", "notes")
        (self.root / "notes").write_text("partial plus edits\n")
        self.assertTrue(self.act()["files"][0]["partial"])
        with self.assertRaises(DesktopError):
            self.act(selected=["notes"])
        for chat_id, version in [(self.chat_id, "old"), ("1" * 32, self.skill.version)]:
            with self.assertRaises(DesktopError):
                desktop.deliver(
                    self.repo,
                    desktop.DeliveryRequest(
                        chat_id=chat_id, position=1, version=version, action="review"
                    ),
                )
        self.assertEqual(self.git("show", ":notes"), "partial")
        self.assertFalse(self.calls)
