import base64
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import desktop
from app.services.page_skills import load as load_page_skill
from app.db.models import Base
from app.services import github, local_git, project_agent, workbench_agent


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.tmp / "项目 A+B"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.root / "demo.txt").write_text("base\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")

    def git(self, *args):
        return subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "commit.gpgSign=false",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-C",
                str(self.root),
                *args,
            ],
            capture_output=True,
            check=True,
        )

    def test_import_is_idempotent_for_regular_and_linked_worktrees(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.enterContext(patch.object(desktop, "Session", sessionmaker(engine)))
        sub = self.root / "src"
        sub.mkdir()
        req = desktop.ImportRequest(directory=str(sub))
        row = desktop.import_checkout(req)
        self.assertLess(row["id"], 0)
        self.assertEqual(
            (row["directory"], row["full_name"]), (str(self.root), self.root.name)
        )
        self.assertEqual(desktop.import_checkout(req)["id"], row["id"])
        tree = self.tmp / "second"
        self.git("worktree", "add", "-q", "-b", "feature", str(tree))
        self.assertTrue((tree / ".git").is_file())
        other = desktop.import_checkout(desktop.ImportRequest(directory=str(tree)))
        self.assertNotEqual(other["id"], row["id"])
        self.assertEqual(
            desktop.local_details(other["id"])["state"]["branch"], "feature"
        )

    def test_branch_switch_preserves_conflicts_and_graph_has_actual_merge_edges(self):
        self.git("switch", "-qc", "topic")
        (self.root / "demo.txt").write_text("topic\n")
        self.git("commit", "-qam", "topic")
        topic = self.git("rev-parse", "HEAD").stdout.decode().strip()
        self.git("switch", "-q", "main")
        (self.root / "demo.txt").write_text("unsaved\n")
        with self.assertRaisesRegex(github.DesktopError, "覆盖"):
            local_git.switch_branch(self.root, "refs/heads/topic", "main")
        self.assertEqual((self.root / "demo.txt").read_text(), "unsaved\n")
        self.git("restore", "demo.txt")
        self.git("merge", "--no-ff", "-qm", "merge", "topic")
        state = local_git.details(self.root)
        self.assertEqual(state["commits"][0]["parents"][1], topic)
        self.git("remote", "add", "origin", "https://github.com/fixture/example.git")
        self.git("update-ref", "refs/remotes/origin/new-topic", topic)
        self.assertEqual(
            local_git.switch_branch(self.root, "refs/remotes/origin/new-topic", "main"),
            "new-topic",
        )
        self.assertEqual(
            self.git("rev-parse", "--abbrev-ref", "@{upstream}").stdout.strip(),
            b"origin/new-topic",
        )

    def test_diff_reads_index_worktree_and_untracked_without_following_links(self):
        target = self.root / "demo.txt"
        target.write_text("index\n")
        self.git("add", "demo.txt")
        target.write_text("saved\n")
        staged, working = local_git.file_diff(self.root, "demo.txt")["sections"]
        self.assertIn("+index", staged["patch"])
        self.assertIn("+saved", working["patch"])
        (self.root / "src").mkdir()
        (self.root / "src" / "new.md").write_text("# 新文件\n")
        self.assertIn(
            "+# 新文件",
            local_git.file_diff(self.root, "src/new.md")["sections"][0]["patch"],
        )
        outside = self.tmp / "other"
        outside.write_text("private test content")
        (self.root / "link").symlink_to(outside)
        self.assertNotIn(
            "private test content",
            local_git.file_diff(self.root, "link")["sections"][0]["patch"],
        )

    def test_project_agent_applies_the_preview_and_rejects_stale_inputs(self):
        path = "文档 A.md"
        (self.root / path).write_text("one")
        result = {
            "reply": "建议修改",
            "edits": [
                {"path": path, "operation": "edit", "content": "two"},
                {"path": "docs/new.md", "operation": "create", "content": "# New\n"},
            ],
        }

        def review_model(*args, tools, **kwargs):
            self.assertEqual(
                tools.dispatch("read_file", path)["content"],
                "one" if not reviews else "user edit",
            )
            reviews.append(True)
            return result

        reviews = []
        with patch.object(project_agent, "structured", side_effect=review_model):
            review = project_agent.ask(self.root, "更新文档", [])
            self.assertEqual((self.root / path).read_text(), "one")
            self.assertIn("+two", review["patch"])
            (self.root / path).write_text("user edit")
            with self.assertRaisesRegex(github.DesktopError, "已变化"):
                project_agent.apply(self.root, review["proposal"])
            self.assertFalse((self.root / "docs/new.md").exists())
            updated = project_agent.ask(self.root, "更新文档", [])
            first = project_agent.apply(self.root, updated["proposal"])
            self.assertEqual(project_agent.apply(self.root, updated["proposal"]), first)
            self.assertEqual((self.root / path).read_text(), "two")
            self.assertEqual((self.root / "docs/new.md").read_text(), "# New\n")
        for path in ("../x", ".git/config", ".env"):
            self.assertFalse(project_agent.allowed(path))

    def test_workbench_resolves_actions_against_the_real_checkout(self):
        row = {
            "id": -3,
            "full_name": "fixture",
            "status": "ready",
            "directory": str(self.root),
        }
        self.git("branch", "feature")
        answer = {
            "reply": "选择分支",
            "action": "switch",
            "target": "-3",
            "value": "feature",
            "visibility": "private",
        }
        with patch.object(workbench_agent, "structured", return_value=answer):
            result = workbench_agent.plan(
                "切换到 feature", [], [row], str(self.tmp), load_page_skill("/local")
            )
        self.assertEqual(result["action"]["ref"], "refs/heads/feature")
        self.assertEqual(result["action"]["expected"], "main")


class ReadmeTests(unittest.TestCase):
    def test_custom_readme_and_partial_success_are_distinct_from_creation_failure(self):
        repo = {key: None for key in github.PROJECT_KEYS}
        repo.update(
            id=37, full_name="fixture/new", visibility="private", default_branch="main"
        )
        content = "# 项目\n\n🌿\n"
        with (
            patch.object(github, "connection", return_value="device"),
            patch.object(github, "github_api") as api,
        ):
            api.side_effect = [{"login": "fixture"}, repo, {"commit": {}}]
            result = github.create_repository(
                owner="fixture",
                name="new",
                description="",
                visibility="private",
                auto_init=True,
                readme=content,
            )
            self.assertEqual(result, repo)
            create, put = api.call_args_list[-2:]
            self.assertFalse(create.kwargs["payload"]["auto_init"])
            self.assertEqual(
                base64.b64decode(put.kwargs["payload"]["content"]).decode(), content
            )
            self.assertNotIn("sha", put.kwargs["payload"])
            api.side_effect = [
                {"login": "fixture"},
                repo,
                github.DesktopError("无法写入"),
                github.DesktopError("未找到", 404),
            ]
            partial = github.create_repository(
                owner="fixture",
                name="new",
                description="",
                visibility="private",
                auto_init=True,
                readme=content,
            )
            self.assertEqual((partial["id"], partial["readme_error"]), (37, "无法写入"))
