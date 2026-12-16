"""Windows path, editor and Git compatibility tests. No desktop or model calls."""

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import unquote

from app.services import (
    agent_files,
    agent_sandbox,
    directory_picker,
    local_git,
    local_release,
    project_agent,
    project_checks,
)
from app.services.errors import DesktopError


class WindowsTests(unittest.TestCase):
    def test_repo_paths(self):
        for path in (
            "C:secret",
            "D:/file",
            "/file",
            "a/CON.txt",
            "file:stream",
            "bad. /a",
            "a/..",
            "a/?",
            r"\\host\repo",
            r"a\..\file",
        ):
            self.assertFalse(agent_files.windows_relative(path), path)
        self.assertTrue(agent_files.windows_relative("源码/hello world.py"))

    def test_snapshot_keeps_crlf_and_unicode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "项目").mkdir()
            name = "项目/one file.py"
            text = "print('你好')\r\n"
            (root / name).write_bytes(text.encode())
            self.assertEqual(agent_files.snapshot(root, name)[0], text)

    def test_apply_crlf_patch_in_local_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            local_git.run_git(root, "init", "-qb", "main")
            name = "示例 file.py"
            original = "print('你好')\r\n"
            (root / name).write_bytes(original.encode())
            changed = original.replace("你好", "再见")
            text, mode = agent_files.snapshot(root, name)
            proposal = project_agent.Proposal(
                root,
                project_agent.revision(root),
                {name: (project_agent.digest(text), mode)},
                project_agent.patch_file(name, text, changed, mode),
                time.monotonic(),
            )
            with patch.dict(project_agent.proposals, {"example": proposal}):
                project_agent.apply(root, "example")
            self.assertEqual((root / name).read_bytes(), changed.encode())

    def test_run_confirmed_check_in_nested_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            local_git.run_git(root, "init", "-qb", "main")
            directory = root / "项目 dev/backend"
            (directory / "tests").mkdir(parents=True)
            (directory / "tests/test_demo.py").write_text(
                "import unittest\nclass Demo(unittest.TestCase):\n    def test_ok(self): pass\n"
            )
            (directory / "package.json").write_text('{"scripts":{"test":"example"}}')
            checks = project_checks.discover(root)
            self.assertTrue(any(c["command"] == "npm run test" for c in checks))
            test = next(c for c in checks if "unittest" in c["argv"])
            self.assertEqual(test["directory"], "项目 dev/backend")
            self.assertEqual(project_checks.run(root, test)["status"], "通过")

    def test_windows_deployment_uses_node_without_batch_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            path = folder / "node_modules/pnpm/bin/pnpm.cjs"
            commands = {
                "pnpm": str(folder / "pnpm.cmd"),
                "node.exe": str(folder / "node.exe"),
            }
            with (
                patch.object(local_release, "os", SimpleNamespace(name="nt")),
                patch("shutil.which", side_effect=commands.get),
            ):
                self.assertIsNone(local_release.command_prefix("pnpm"))
                path.parent.mkdir(parents=True)
                path.touch()
                self.assertEqual(
                    local_release.command_prefix("pnpm"),
                    [commands["node.exe"], str(path)],
                )
                self.assertFalse(local_release.artifact("./run.bat"))

    @patch("sys.platform", "win32")
    def test_no_unisolated_fallback(self):
        self.assertIsNone(agent_sandbox.backend())

    @patch("sys.platform", "win32")
    def test_no_replace_clone(self):
        stage = Mock()
        stage.rename.side_effect = FileExistsError
        with self.assertRaises(DesktopError) as error:
            local_git.publish(stage, Mock())
        self.assertEqual(error.exception.status, 409)

    @patch("sys.platform", "win32")
    def test_folder_name_not_part_of_powershell_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve() / "中文 & space"
            folder.mkdir()
            command = directory_picker.picker_command(str(folder))
            self.assertEqual(command[-1], str(folder))
            self.assertNotIn(str(folder), command[-2])

    def test_desktop_editor_link(self):
        from app.api import desktop

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".git").mkdir()
            filename = "hello # 中文.py"
            (root / filename).touch()
            row = Mock(status="ready", directory=str(root), full_name="demo")
            request = Mock(headers={"host": "127.0.0.1:8100"})
            with (
                patch.object(desktop, "Session"),
                patch.object(desktop, "fetch_checkout", return_value=row),
                patch("sys.platform", "win32"),
                patch.object(desktop.editor, "open") as launch,
            ):
                link = desktop.open_editor(1, request, Mock(), filename)
                self.assertTrue(link["desktop"])
                self.assertIn("%23", link["url"])
                self.assertTrue(unquote(link["url"]).endswith(filename))
                launch.assert_not_called()
