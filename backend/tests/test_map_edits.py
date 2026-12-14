import json
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import desktop
from app.db.models import DesktopSetting
from app.services import map_edits
from app.services.errors import DesktopError


class EditableMapTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        DesktopSetting.__table__.create(engine)
        self.sessions = sessionmaker(engine)
        self.enterContext(patch.object(desktop, "Session", self.sessions))
        self.enterContext(
            patch.object(desktop, "ready_directory", return_value=Path("/example"))
        )
        self.settings = self.enterContext(
            patch.object(desktop, "map_settings", return_value=("draft-key",))
        )
        self.version = "a" * 24
        self.graph = dict(
            nodes=[], edges=[], overview={"modules": []}, version=self.version
        )
        self.enterContext(
            patch.object(desktop.project_map, "build", return_value=self.graph)
        )
        ref = dict(path="run.py", line=7)
        task = dict(
            id="ai:0",
            title="录入",
            text="新增数据",
            files=["run.py"],
            members=[],
            **ref,
        )
        self.base = dict(
            purpose=dict(title="示例", text="数据管理", **ref),
            areas=[task, dict(task, id="ai:1", title="查询")],
            connections=[
                dict(
                    source="ai:0",
                    target="ai:1",
                    type="影响",
                    label="录入",
                    description=desc,
                    evidence=[ref, dict(ref, line=9)],
                )
                for desc in ("更新条数", "刷新列表")
            ],
            flow=[],
            version=self.version,
        )
        self.generate(self.base)
        self.loaded = self.read()
        self.payload = dict(
            version=self.version,
            revision=self.loaded["revision"],
            purpose=dict(title="数据中心", text="说明"),
            areas=[
                dict(task, title="我的录入"),
                self.base["areas"][1],
                dict(id="user:3", title="导出", path="untrusted", line=99),
            ],
            connections=[
                dict(e, original=i) for i, e in enumerate(self.base["connections"])
            ]
            + [dict(source="ai:1", target="user:3", label="下载", evidence=[ref])],
            flow=["ai:0", "user:3"],
        )

    def generate(self, base):
        with self.sessions.begin() as db:
            db.merge(
                DesktopSetting(
                    name=desktop.map_report_name(1, ""),
                    value=json.dumps(dict(key="draft-key", report=base)),
                )
            )

    def read(self):
        return desktop.saved_map_analysis(1, self.graph["version"])

    def save(self, **changes):
        return desktop.save_map_edits(
            1, map_edits.Edit(**dict(self.payload, **changes))
        )

    def test_edits_persist_separately_from_new_drafts_and_no_fake_evidence(self):
        result = self.save()
        self.assertEqual(result, self.read())
        self.assertEqual(result["flow"][0]["title"], "我的录入")
        self.assertNotIn("path", result["areas"][-1])
        self.assertEqual(result["connections"][-1]["evidence"], [])
        self.assertEqual(
            [e["description"] for e in result["architecture"]["links"]],
            ["更新条数", "刷新列表", ""],
        )
        self.assertEqual(result["architecture"]["nodes"][0]["label"], "我的录入")
        self.generate(dict(self.base, revision="new"))
        self.assertEqual(self.read(), result)
        self.assertEqual(
            desktop.saved_map_analysis(1, self.version, draft=True)["revision"], "new"
        )
        self.assertIsNone(desktop.saved_map_analysis(1, self.version, "src/sub"))
        with self.assertRaises(DesktopError):
            self.save(
                revision=result["revision"], draft_revision=self.loaded["revision"]
            )
        adopted = self.save(
            revision=result["revision"], draft_revision="new", connections=[]
        )
        self.assertEqual(adopted["connections"], [])

    def test_changed_sources_keep_user_graph_and_hide_old_locations_without_a_model(
        self,
    ):
        first = self.save()
        self.settings.side_effect = AssertionError(
            "personal maps must not require model settings"
        )
        self.graph["version"] = "b" * 24
        stale = self.read()
        self.assertTrue(stale["stale"])
        self.assertNotIn("path", stale["purpose"])
        self.assertNotIn("path", stale["flow"][0])
        self.assertFalse(stale["areas"][0]["files"])
        self.assertFalse(stale["connections"][0]["evidence"])
        with self.assertRaises(DesktopError):
            self.save(revision=first["revision"])
        self.assertTrue(
            self.save(version="b" * 24, revision=first["revision"])["stale"]
        )

    def test_redirect_and_deletion_do_not_leave_dangling_edges(self):
        links = [dict(self.payload["connections"][0], target="user:3")]
        result = self.save(connections=links, areas=self.payload["areas"][::2])
        self.assertEqual(result["connections"][0]["evidence"], [])
        self.assertEqual(len(result["architecture"]["nodes"]), 2)
        self.assertEqual(len(result["architecture"]["links"]), 1)

    def test_invalid_graph_and_stale_save_do_not_overwrite(self):
        for change in [
            dict(flow=["user:gone"]),
            dict(areas=self.payload["areas"][:1]),
            dict(areas=self.payload["areas"] * 2),
            dict(connections=[dict(source="ai:0", target="ai:0", label="自己")]),
        ]:
            with self.assertRaises(DesktopError):
                self.save(**change)
        first = self.save()
        with self.assertRaises(DesktopError) as error:
            self.save()
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(self.read(), first)
