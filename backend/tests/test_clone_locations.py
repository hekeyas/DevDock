import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import desktop
from app.db.models import DesktopSetting, GitCheckout
from app.services.github import DesktopError
from app.services.local_git import absolute_directory, browse_directories


class CloneLocationTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve()
        self.original = self.root / "initial"
        self.enterContext(patch.dict(os.environ, DEVDOCK_REPOS_DIR=str(self.original)))
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        DesktopSetting.__table__.create(engine)
        GitCheckout.__table__.create(engine)
        self.sessions = sessionmaker(engine)
        self.enterContext(patch.object(desktop, "Session", self.sessions))
        self.github = self.enterContext(
            patch.object(
                desktop.github,
                "repository",
                side_effect=lambda repo_id: {
                    "id": repo_id,
                    "full_name": f"octo/project-{repo_id}",
                    "visibility": "public",
                },
            )
        )

    def enqueue(self, repo_id, root=None):
        return desktop.enqueue(desktop.CloneRequest(github_id=repo_id, root=root))

    def test_saved_default_and_one_time_root_are_independent(self):
        first = self.enqueue(1)
        saved, custom = self.root / "开发 目录", self.root / "custom"
        desktop.save_clone_root(desktop.CloneRootRequest(root=str(saved)))
        self.assertEqual(desktop.checkouts()["root"], str(saved))
        self.assertFalse(saved.exists())
        second = self.enqueue(2)
        third = self.enqueue(3, str(custom))
        self.assertEqual(Path(first["directory"]), self.original / "octo/project-1")
        self.assertEqual(Path(second["directory"]), saved / "octo/project-2")
        self.assertEqual(Path(third["directory"]), custom / "octo/project-3")
        library = desktop.checkouts()
        self.assertEqual(library["root"], str(saved))
        self.assertIn(first, library["items"])
        self.assertEqual(self.enqueue(1)["directory"], first["directory"])

    def test_retry_may_change_target_but_active_work_is_not_retargeted(self):
        one, two = str(self.root / "one"), str(self.root / "two")
        first = self.enqueue(1, one)
        self.assertEqual(self.enqueue(1, one), first)
        with self.assertRaises(DesktopError) as conflict:
            self.enqueue(1, two)
        self.assertEqual(conflict.exception.status, 409)
        with self.sessions.begin() as db:
            db.get(GitCheckout, 1).status = "failed"
        retry = self.enqueue(1, two)
        self.assertEqual(Path(retry["directory"]), Path(two) / "octo/project-1")
        with self.sessions.begin() as db:
            db.get(GitCheckout, 1).status = "ready"
        Path(retry["directory"]).mkdir(parents=True)
        with self.assertRaises(DesktopError):
            self.enqueue(1, one)
        self.assertEqual(
            desktop.checkouts()["items"][0]["directory"], retry["directory"]
        )

    def test_browsing_directories_and_validating_paths(self):
        folder = self.root / "新 项目"
        folder.mkdir()
        (self.root / ".hidden").mkdir()
        file = self.root / "file.txt"
        file.touch()
        listing = browse_directories(str(self.root))
        self.assertEqual(listing["folders"], [folder.name])
        self.assertEqual(listing["parent"], str(self.root.parent))
        self.assertEqual(
            browse_directories(str(folder / "new"))["directory"], str(folder)
        )
        self.assertEqual(absolute_directory("~"), Path.home().resolve())
        with patch("app.services.local_git.os.access", return_value=False):
            with self.assertRaisesRegex(DesktopError, "写入"):
                desktop.save_clone_root(desktop.CloneRootRequest(root=str(folder)))
        for value in ("relative", "", str(file), str(file / "sub"), "/a\x00b"):
            with self.subTest(value=value), self.assertRaises(DesktopError):
                desktop.save_clone_root(desktop.CloneRootRequest(root=value))
        with self.assertRaises(DesktopError):
            self.enqueue(1, "relative")
        self.github.assert_not_called()
        self.assertEqual(desktop.checkouts(), {"root": str(self.original), "items": []})
