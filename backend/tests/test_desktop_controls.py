import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import desktop
from app.db.models import Base
from app.services import directory_picker, github, local_git


class AccountControlsTests(unittest.IsolatedAsyncioTestCase):
    async def test_logout_persists_and_gates_remote_operations_until_explicit_login(
        self,
    ):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        engine = create_engine("sqlite:///" + str(root / "state.sqlite"))
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        sessions = sessionmaker(engine)
        self.enterContext(patch.object(github, "Session", sessions))
        self.enterContext(patch.object(desktop, "Session", sessions))
        cli = self.enterContext(
            patch.object(github, "gh_executable", return_value="gh")
        )
        run = self.enterContext(patch("app.services.github.subprocess.run"))
        run.return_value.returncode = 0
        run.return_value.stdout = '{"login":"example"}'
        self.assertEqual(desktop.account(), {"login": "example"})

        await desktop.logout()
        self.assertTrue(desktop.account()["disconnected"])
        self.assertEqual(github.connection(), "disconnected")
        for operation in (
            desktop.repositories,
            lambda: desktop.enqueue(desktop.CloneRequest(github_id=7)),
            lambda: local_git.git_env(network=True),
        ):
            with self.assertRaises(github.DesktopError) as denied:
                operation()
            self.assertEqual(denied.exception.status, 401)
        self.assertEqual(desktop.checkouts()["items"], [])
        self.assertEqual(cli.call_count, 1)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(await desktop.reconnect(), {"login": "example"})
        self.assertEqual(github.connection(), "system")

    def test_device_account_uses_its_own_configuration_for_git_and_gh(self):
        with (
            patch.object(github, "connection", return_value="device"),
            patch.dict(os.environ, GH_TOKEN="fixture", GITHUB_TOKEN="fixture"),
        ):
            for env in (github.network_env(), local_git.git_env(network=True)):
                self.assertEqual(env["GH_CONFIG_DIR"], str(github.DEVICE_CONFIG))
                self.assertNotIn("GH_TOKEN", env)
                self.assertNotIn("GITHUB_TOKEN", env)


class FolderPickerTests(unittest.IsolatedAsyncioTestCase):
    async def test_selected_path_and_cancellation(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        selected = root / "目录 'A B'"
        selected.mkdir()
        with patch.object(directory_picker.sys, "platform", "darwin"):
            command = directory_picker.picker_command(str(selected / "new"))
            self.assertEqual(command[-1], str(selected))
            self.assertIn("choose folder", command[2])
            self.assertNotIn(str(selected), command[2])
        for output, expected in ((str(selected) + "/", str(selected)), ("", None)):
            command = [sys.executable, "-c", "import sys; print(sys.argv[1])", output]
            with (
                self.subTest(output=output),
                patch.object(directory_picker, "picker_command", return_value=command),
            ):
                result = await directory_picker.pick_directory(
                    None, AsyncMock(return_value=False)
                )
                self.assertEqual(result, expected)
