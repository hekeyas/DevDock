import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services.github import DesktopError, DeviceLogin
from app.services.local_git import (
    clone,
    destination,
    details,
    origin_url,
    publish,
    pull,
)


class LocalCheckoutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "example" / "project"
        self.repo.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", origin_url("example/project"))

    def git(self, *args):
        return subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "user.email=dev@example.org",
                "-c",
                "user.name=DevDock Test",
                "-C",
                str(self.repo),
                *args,
            ],
            check=True,
            capture_output=True,
        )

    def test_checkout_history_and_unusual_filenames(self):
        self.assertEqual(details(self.repo)["commits"], [])
        name = "变更\r文件\n记录.txt"
        (self.repo / name).write_text("sample")
        self.assertEqual(details(self.repo)["changes"], [{"code": "??", "path": name}])
        self.git("add", ".")
        self.git("-c", "commit.gpgSign=false", "commit", "-qm", "第一个提交")
        state = details(self.repo)
        self.assertEqual((state["branch"], state["changes"]), ("main", []))
        self.assertEqual(state["commits"][0]["subject"], "第一个提交")
        self.git("checkout", "-q", "--detach")
        self.assertTrue(details(self.repo)["detached"])

    def test_retry_reuses_clone_and_preserves_untracked_file(self):
        local_file = self.repo / "work.txt"
        local_file.write_text("keep")
        asyncio.run(clone("example/project", self.repo, lambda *_: None))
        self.assertEqual(local_file.read_text(), "keep")
        with self.assertRaisesRegex(DesktopError, "未提交"):
            pull(self.repo, "example/project")
        self.git("remote", "set-url", "origin", origin_url("example/another"))
        with self.assertRaises(DesktopError):
            asyncio.run(clone("example/project", self.repo, lambda *_: None))
        self.assertEqual(local_file.read_text(), "keep")

    def test_destination_refuses_escape_and_symlink(self):
        for name in ("../project", "owner/..", "some/a/b", "owner/.GIT"):
            with self.subTest(name=name), self.assertRaises(DesktopError):
                destination(name, self.root)
        (self.root / "link").symlink_to(self.repo.parent, target_is_directory=True)
        with self.assertRaises(DesktopError):
            destination("link/project", self.root)

    def test_atomic_publish_preserves_existing_empty_directory(self):
        source, target = self.root / "new", self.root / "occupied"
        source.mkdir()
        target.mkdir()
        (source / "code").write_text("new")
        with self.assertRaises(DesktopError):
            publish(source, target)
        self.assertEqual(list(target.iterdir()), [])
        publish(source, self.root / "free")
        self.assertEqual((self.root / "free" / "code").read_text(), "new")


class DeviceLoginTests(unittest.IsolatedAsyncioTestCase):
    async def test_flow_reports_code_until_authorized(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "gh"
            binary.write_text(
                "#!/bin/sh\necho 'First copy your one-time code: ABCD-1234' >&2\nsleep 0.25\n"
            )
            binary.chmod(0o700)
            login = DeviceLogin()
            with patch("app.services.github.gh_executable", return_value=str(binary)):
                self.assertEqual(login.start()["phase"], "waiting")
                task = login.task
                login.start()
                self.assertIs(login.task, task)
                async with asyncio.timeout(3):
                    while not login.code:
                        await asyncio.sleep(0.01)
                self.assertEqual(login.snapshot()["code"], "ABCD-1234")
                await task
                self.assertEqual(login.phase, "complete")
                self.assertIsNone(login.code)
