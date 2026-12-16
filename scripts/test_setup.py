"""Regression tests for the local installer. Run with python3 -m unittest scripts.test_setup."""

import io
import os
import re
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, call, patch

from scripts import setup


class LocalInstallTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(os.environ, {}, clear=True))
        stack.enter_context(redirect_stdout(io.StringIO()))
        location = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(setup, "STATE", location))
        stack.enter_context(patch.object(setup, "PID", location / "setup.pid"))

    def test_published_instructions_match(self):
        readme = (setup.ROOT / "README.md").read_text(encoding="utf-8")
        site = (setup.ROOT / "site/public/index.html").read_text(encoding="utf-8")
        for element in ("install-prompt", "commands", "windows-commands"):
            snippet = re.search(rf'id="{element}">([^<]+)<', site)[1]
            self.assertIn("\n" + snippet + "\n", readme)
        self.assertIn("INSTALL.md", site)
        self.assertTrue((setup.ROOT / "INSTALL.md").is_file())

    @patch("scripts.setup.platform.system", return_value="Linux")
    @patch("scripts.setup.os.geteuid", return_value=1000, create=True)
    @patch("scripts.setup.shutil.which", return_value=None)
    @patch("scripts.setup.socket.socket")
    @patch("scripts.setup.subprocess.run")
    def test_preflight_does_not_install_or_migrate(self, run, sock, *_):
        os.environ["DATABASE_URL"] = "not-for-installation"
        sock.return_value.__enter__.return_value.bind.side_effect = OSError(48, "busy")
        with self.assertRaises(SystemExit) as caught:
            setup.setup()
        message = str(caught.exception)
        for name in ("uv", "pnpm", "DATABASE_URL", "3100", "8100"):
            self.assertIn(name, message)
        self.assertNotIn(os.environ["DATABASE_URL"], message)
        run.assert_not_called()

    @patch("scripts.setup.http.client.HTTPConnection")
    def test_http_200_alone_is_not_ready(self, http):
        response = http.return_value.getresponse.return_value
        response.status = 200
        response.read.side_effect = [
            b"<title>Other app</title>",
            b"{}",
            b'{"status":"ready"}',
        ]
        self.assertFalse(setup.probe(3100, "/"))
        self.assertFalse(setup.probe(8100, setup.HEALTH))
        self.assertTrue(setup.probe(8100, setup.HEALTH))
        response.status = 302
        self.assertFalse(setup.probe(3100, "/"))

    @patch("scripts.setup.probe", side_effect=[True, True, False])
    def test_frontend_proxy_is_required(self, probe):
        with self.assertRaisesRegex(SystemExit, "前端代理"):
            setup.verify()
        self.assertEqual(
            probe.call_args_list,
            [call(8100, setup.HEALTH), call(3100, "/"), call(3100, setup.HEALTH)],
        )

    @patch("scripts.setup.os.kill")
    @patch("scripts.setup.subprocess.run")
    def test_stop_ignores_stale_pid(self, run, kill):
        setup.PID.write_text("456")
        run.return_value = Mock(returncode=0, stdout="bash /unrelated/scripts/dev.sh")
        setup.stop()
        kill.assert_not_called()

    @patch("scripts.setup.verify")
    @patch("scripts.setup.doctor")
    @patch("scripts.setup.subprocess.run")
    def test_running_copy_is_reused(self, run, doctor, verify):
        setup.PID.write_text("123")
        run.return_value = Mock(returncode=0, stdout=" ".join(setup.SERVER))
        setup.setup()
        doctor.assert_not_called()
        verify.assert_called_once_with()

    @patch("scripts.setup.doctor")
    @patch("scripts.setup.subprocess.run")
    @patch("scripts.setup.subprocess.Popen")
    @patch("scripts.setup.verify", side_effect=SystemExit("not ready"))
    def test_failed_boot_stops_only_new_supervisor(self, verify, start, *_):
        server = start.return_value
        server.poll.return_value = None
        with self.assertRaisesRegex(SystemExit, "not ready"):
            setup.setup()
        verify.assert_called_once_with(server)
        server.terminate.assert_called_once_with()
        server.wait.assert_called_once()
        self.assertFalse(setup.PID.exists())
