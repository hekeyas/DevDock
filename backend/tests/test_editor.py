import tempfile
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi import Request, Response
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.desktop import open_editor
from app.db.models import GitCheckout
from app.services.editor import EditorConnection
from app.services.github import DesktopError


def local_request(host="localhost"):
    return Request(
        {
            "type": "http",
            "method": "POST",
            "headers": [
                (b"host", b"127.0.0.1:8100"),
                (b"origin", f"http://{host}:3100".encode()),
                (b"x-devdock-client", b"desktop"),
            ],
        }
    )


class EditorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "有空格的 C++ 项目"
        (self.path / ".git").mkdir(parents=True)
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        GitCheckout.__table__.create(engine)
        self.sessions = sessionmaker(engine)
        with self.sessions.begin() as db:
            db.add(
                GitCheckout(
                    id=7,
                    full_name="demo/editor",
                    directory=str(self.path),
                    visibility="public",
                    status="ready",
                    message="done",
                )
            )
        self.enterContext(patch("app.api.desktop.Session", self.sessions))
        self.runtime = self.enterContext(
            patch(
                "app.api.desktop.editor.open",
                return_value=EditorConnection(
                    12345, "/workbench/test/", "test-only-session"
                ),
            )
        )

    def test_session_opens_the_selected_folder_on_the_browser_host(self):
        for host in ("localhost", "127.0.0.1"):
            with self.subTest(host=host):
                response = Response()
                session = open_editor(7, local_request(host), response)
                url = urlsplit(session["url"])
                self.assertEqual((url.hostname, url.port), (host, 12345))
                self.assertEqual(parse_qs(url.query), {"folder": [str(self.path)]})
                self.assertEqual(session["full_name"], "demo/editor")
                cookie = SimpleCookie(response.headers["set-cookie"])["devdock_editor"]
                self.assertEqual(cookie["path"], url.path)
                self.assertTrue(cookie["httponly"])
                self.assertEqual(cookie["samesite"], "strict")
                self.assertNotIn(cookie.value, str(session))

    def test_missing_or_pending_checkout_does_not_launch_the_editor(self):
        with self.assertRaises(DesktopError) as missing:
            open_editor(11, local_request(), Response())
        self.assertEqual(missing.exception.status, 404)
        with self.sessions.begin() as db:
            db.get(GitCheckout, 7).status = "cloning"
        with self.assertRaises(DesktopError) as pending:
            open_editor(7, local_request(), Response())
        self.assertEqual(pending.exception.status, 409)
        self.runtime.assert_not_called()

    def test_moved_working_copy_is_reported_before_launch(self):
        self.path.rename(self.path.with_name("moved"))
        with self.assertRaises(DesktopError) as moved:
            open_editor(7, local_request(), Response())
        self.assertEqual(moved.exception.status, 409)
        self.runtime.assert_not_called()
