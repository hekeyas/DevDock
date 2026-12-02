import unittest
from unittest.mock import patch
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models import Base, GitCheckout
from app.services import chat_context, project_preferences
from app.services.errors import DesktopError


class ChatContextTests(unittest.TestCase):
    def test_repo_isolation_compaction_and_explicit_memory(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        sessions = sessionmaker(engine)
        with sessions.begin() as db:
            for repo in [1, 2]:
                db.add(
                    GitCheckout(
                        id=repo,
                        full_name=str(repo),
                        directory="/" + str(repo),
                        visibility="local",
                        status="ready",
                        message="",
                    )
                )
            chat = chat_context.create(db, "project:1")
        data = SimpleNamespace(
            chat_id=chat["id"],
            revision=0,
            page="/local/1/agent",
            version="v",
            message="start",
        )

        def answer(history):
            return {"reply": "ok", "remember": "用 pnpm" if not history else ""}

        with (
            patch.object(chat_context, "Session", sessions),
            patch.object(
                chat_context.agent_model,
                "structured",
                return_value={"summary": "之前的任务"},
            ),
        ):
            for n in range(7):
                data.revision = n
                reply = chat_context.run("project:1", data, answer, None, 1)
            self.assertEqual(reply["context"]["summary"], "之前的任务")
            self.assertEqual(reply["context"]["recent"], 3)
            with self.assertRaises(DesktopError):
                chat_context.run("project:1", data, answer, None, 1)
        with sessions() as db:
            self.assertEqual(
                len(chat_context.turns(db, "project:1", chat["id"])["turns"]), 14
            )
            with self.assertRaises(DesktopError):
                chat_context.turns(db, "project:2", chat["id"])
            self.assertEqual(
                project_preferences.read(db, 1).memories[0].source, chat["id"]
            )
            self.assertFalse(project_preferences.read(db, 2).memories)
        engine.dispose()

    def test_project_handoff_returns_to_its_original_workbench_chat(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        sessions = sessionmaker(engine)
        data = SimpleNamespace(
            page="/local/1",
            source_page="/local/1",
            message="阅读入口",
            active_file=None,
            version="v",
            revision=0,
        )
        task = {
            "repo_id": 1,
            "task": data.message,
            "file": None,
            "source_page": data.page,
        }
        with sessions.begin() as db:
            parent = chat_context.create(db, "workbench:user")
            project = chat_context.create(db, "project:1")
        with patch.object(chat_context, "Session", sessions):
            data.chat_id = parent["id"]
            chat_context.run(
                "workbench:user",
                data,
                lambda _: {
                    "reply": "交接",
                    "action": {"kind": "handoff_project", "handoff": task},
                },
                None,
            )
            with sessions() as db:
                origin = chat_context.handoff_source(
                    db, "workbench:user", parent["id"], 1, 1, data
                )
                with self.assertRaises(DesktopError):
                    chat_context.handoff_source(
                        db, "workbench:user", parent["id"], 1, 2, data
                    )
            data.chat_id = project["id"]
            chat_context.run(
                "project:1",
                data,
                lambda _: {
                    "reply": "入口是 main.py",
                    "origin": origin,
                    "files": ["main.py"],
                    "changed": [],
                },
                None,
                1,
            )
        with sessions() as db:
            self.assertIn(
                "入口是 main.py",
                chat_context.turns(db, "workbench:user", parent["id"])["turns"][1][
                    "result"
                ]["reports"][0],
            )
        engine.dispose()
