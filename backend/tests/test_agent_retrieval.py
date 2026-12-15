"""Offline retrieval boundaries, versioned excerpts and ranking behavior."""

import tempfile
import unittest
from pathlib import Path

from app.services import local_git, project_agent, project_map
from app.services.agent_graph import TaskMap
from app.services.agent_retrieval import MAX_SNIPPET, Retrieval
from app.services.errors import DesktopError


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        local_git.run_git(self.root, "init", "-q")
        self.path = self.root / "stock.py"
        self.path.write_text("def receiveRefund():\n    # 退货入库\n    return True\n")

    def create(self):
        graph = TaskMap(project_map.build(self.root))
        return Retrieval(self.root, graph, project_agent.inventory_paths(self.root))

    def test_chinese_and_case_boundaries_and_host_ids(self):
        index = self.create()
        first = index.retrieve("如何退货入库")
        self.assertEqual(first[0]["line"], 2)
        self.assertEqual(index.retrieve("receive_refund")[0]["line"], 1)
        self.assertEqual(index.retrieve("receiveRefund")[0]["path"], "stock.py")
        with self.assertRaises(DesktopError):
            index.retrieve("receiveRefund")
        report = index.report(["E1", "E999", "E1"])
        self.assertEqual([h["id"] for h in report["hits"] if h["cited"]], ["E1"])
        self.assertNotIn("return True", str(report))
        self.assertEqual(report["rounds"], 3)
        self.assertEqual(len(report["hits"]), 2)
        self.assertFalse(any(h["cited"] for h in index.report("E1")["hits"]))

    def test_updated_source_drops_old_results_and_rejects_old_preview(self):
        old = self.create()
        self.assertTrue(old.retrieve("receiveRefund"))
        self.path.write_text("def cancelOrder(): return False\n")
        self.assertFalse(old.retrieve("receiveRefund"))
        fresh = self.create()
        self.assertNotEqual(old.graph.version, fresh.graph.version)
        self.assertTrue(fresh.retrieve("cancel_order"))
        with self.assertRaises(DesktopError) as exc:
            project_map.excerpt(self.root, "stock.py", 1, old.graph.version)
        self.assertEqual(exc.exception.status, 409)

    def test_ignored_private_and_linked_files_are_never_candidates(self):
        (self.root / ".gitignore").write_text("hidden.py\n")
        for file in ("hidden.py", ".env.py", ".env"):
            (self.root / file).write_text("hiddenMarker = 3\n")
        (self.root / "alias.py").symlink_to(self.root / "hidden.py")
        (self.root / "binary.py").write_bytes(b"hiddenMarker\0")
        index = self.create()
        self.assertEqual(index.paths, ("stock.py",))
        self.assertFalse(index.retrieve("hiddenMarker", active_file="hidden.py"))

    def test_no_graph_fallback_and_no_lone_compound_fragment(self):
        index = self.create()
        for q in ("轨道校准", "unexpectedRemoteRefund"):
            self.assertFalse(
                index.retrieve(q, view=index.graph.lookup(q, initial=True))
            )
        self.assertEqual(
            index.retrieve("轨道校准", active_file="stock.py")[0]["signals"],
            ["当前文件"],
        )

    def test_window_limits_drafts_and_deduplication(self):
        for i in range(8):
            (self.root / f"file{i}.py").write_text("costCode = 42\n" * 50)
        index = self.create()
        paths = [h["path"] for h in index.retrieve("costCode")]
        self.assertEqual(len(set(paths)), 5)
        follow = index.retrieve("costCode", drafts=paths)
        self.assertEqual(len(follow), 3)
        self.assertTrue(set(paths).isdisjoint(h["path"] for h in follow))

    def test_large_indexed_source_bounded_evidence(self):
        self.path.write_text(
            "# " + "a" * 52000 + "\n\n" + "codeRef = '" + "x" * 980 + "'\n"
        )
        hit = self.create().retrieve("codeRef")[0]
        self.assertEqual(hit["line"], 3)
        self.assertIn("codeRef", hit["snippet"])
        self.assertLessEqual(len(hit["snippet"]), MAX_SNIPPET)

    def test_old_graph_without_sources_has_no_results(self):
        index = Retrieval(self.root, TaskMap({}), ["stock.py"])
        self.assertEqual(index.retrieve("receiveRefund"), [])
        self.assertEqual(index.report()["files"], 0)
