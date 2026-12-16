"""Exercise Windows lifecycle decisions without touching a live installation."""

import os
import tempfile
import unittest
from contextlib import ExitStack, nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import windows


class WindowsSetupTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = root
        for name, value in {
            "STATE": root,
            "STOP": root / "stop",
            "DATA": root / "data",
            "PASSWORD": root / "db.key",
        }.items():
            stack.enter_context(patch.object(windows, name, value))
        stack.enter_context(patch.dict(os.environ, {"DATABASE_URL": ""}))

    @patch(
        "scripts.windows.subprocess.check_output",
        return_value=b'"pc\\user","S-1-5-21-1-2-3-1001"\r\n',
    )
    @patch("scripts.windows.subprocess.run")
    def test_grant_creator_access_only_on_new_state(self, execute, identity):
        state = self.root / "new state"
        with (
            patch.object(windows, "STATE", state),
            patch.dict(os.environ, {"SystemRoot": str(self.root)}),
        ):
            windows.create_state()
            windows.create_state()
        identity.assert_called_once()
        execute.assert_called_once()
        self.assertEqual(
            execute.call_args.args[0][1:],
            [state, "/grant", "*S-1-5-21-1-2-3-1001:(OI)(CI)M", "/q"],
        )

    def test_doctor_does_not_migrate_external_db(self):
        os.environ["DATABASE_URL"] = "existing-db"
        with patch.object(windows.subprocess, "run") as run:
            with self.assertRaisesRegex(SystemExit, "DATABASE_URL") as error:
                windows.doctor()
            self.assertNotIn("existing-db", str(error.exception))
            run.assert_not_called()

    def test_choose_matching_database_major(self):
        windows.DATA.mkdir()
        (windows.DATA / "PG_VERSION").write_text("16")
        for name in ("postgres", "pg_ctl", "initdb"):
            (self.root / (name + ".exe")).touch()
        with (
            patch.dict(
                os.environ, {"PGBIN": str(self.root), "ProgramFiles": str(self.root)}
            ),
            patch("shutil.which", return_value=None),
            patch(
                "subprocess.check_output", return_value=b"pg_ctl (PostgreSQL) 16.4"
            ) as version,
        ):
            self.assertEqual(windows.postgres_bin(), self.root)
            version.return_value = b"pg_ctl (PostgreSQL) 17.1"
            with self.assertRaisesRegex(SystemExit, "16"):
                windows.postgres_bin()

    @patch("scripts.windows.postgres_bin")
    @patch("scripts.windows.subprocess.run")
    def test_private_cluster_lifecycle(self, execute, pg):
        pg.return_value = self.root
        with self.assertRaisesRegex(RuntimeError, "migration"):
            with windows.database():
                raise RuntimeError("migration")
        init, start, stop = [c.args[0] for c in execute.call_args_list]
        self.assertIn("scram-sha-256", init)
        self.assertNotIn(windows.PASSWORD.read_text(), str(execute.call_args_list))
        self.assertIn("-h 127.0.0.1 -p 5442", start)
        self.assertEqual(stop[-1], "stop")
        windows.DATA.mkdir()
        (windows.DATA / "PG_VERSION").write_text("16")
        execute.reset_mock()
        with windows.database():
            pass
        self.assertEqual(execute.call_count, 2)

    @patch("scripts.windows.postgres_bin")
    @patch("scripts.windows.subprocess.run")
    def test_never_overwrite_an_unrecognized_database(self, execute, pg):
        windows.DATA.mkdir()
        (windows.DATA / "keep").touch()
        with self.assertRaisesRegex(SystemExit, "PG_VERSION"):
            with windows.database():
                self.fail()
        execute.assert_not_called()

    @patch("scripts.windows.postgres_bin")
    @patch("scripts.windows.subprocess.run")
    def test_existing_database_requires_original_key(self, execute, pg):
        windows.DATA.mkdir()
        (windows.DATA / "PG_VERSION").write_text("17")
        with self.assertRaisesRegex(SystemExit, "postgres-win.key"):
            with windows.database():
                self.fail()
        self.assertFalse(windows.PASSWORD.exists())
        execute.assert_not_called()

    @patch("scripts.windows.running", side_effect=[True, False])
    def test_missing_shutdown_acknowledgement(self, running):
        with self.assertRaisesRegex(SystemExit, "无法确认"):
            windows.stop()

    @patch("scripts.windows.running", return_value=True)
    @patch("scripts.windows.doctor")
    def test_reuse_requires_verification(self, doctor, _):
        verify = Mock()
        windows.setup(verify)
        verify.assert_called_once_with()
        doctor.assert_not_called()

    @patch("scripts.windows.running", return_value=False)
    @patch("scripts.windows.doctor")
    @patch("scripts.windows.subprocess.run")
    def test_failed_boot_requests_cleanup(self, execute, *_):
        with (
            patch.object(windows.subprocess, "CREATE_NO_WINDOW", 1, create=True),
            patch.object(
                windows.subprocess, "CREATE_NEW_PROCESS_GROUP", 2, create=True
            ),
            patch("shutil.which", return_value="pnpm.cmd"),
            patch("subprocess.Popen") as start,
        ):
            with self.assertRaisesRegex(SystemExit, "failed"):
                windows.setup(Mock(side_effect=SystemExit("failed")))
            self.assertTrue(windows.STOP.exists())
            start.return_value.wait.assert_called_once()
            self.assertEqual(
                execute.call_args_list[0].args[0], ["uv", "sync", "--locked"]
            )
            self.assertEqual(
                execute.call_args_list[1].args[0],
                ["pnpm.cmd", "install", "--frozen-lockfile"],
            )

    def test_busy_lock_and_idle_stop_do_not_signal_any_pid(self):
        with patch("scripts.windows.lock", return_value=nullcontext(False)):
            with self.assertRaises(SystemExit):
                windows.run("stop", Mock())
        with patch("scripts.windows.running", return_value=False):
            windows.stop()
        self.assertFalse(windows.STOP.exists())

    @unittest.skipUnless(os.name == "nt", "Windows file locking")
    def test_service_lock_released_at_exit(self):
        self.assertFalse(windows.running())
        with windows.lock("windows.run.lock") as locked:
            self.assertTrue(locked)
            self.assertTrue(windows.running())
        self.assertFalse(windows.running())
