import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.services import project_agent, project_map
from app.services.errors import DesktopError


class ProjectMapTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        files = {
            ".gitignore": "ignored.py\n",
            "ignored.py": "invalid",
            ".env.py": "secret = 1",
            "helper.py": "def message():\n    return 'old'\n",
            "api.py": "from helper import message\nfrom fastapi import FastAPI\napp = FastAPI()\n@app.get('/items/{key}')\ndef item(key):\n    return message()\n",
            "screen.ts": "export function load(key: string) { return fetch(`/items/${key}`); }\n",
            "package.json": json.dumps({"scripts": {"dev": "example"}}),
        }
        for path, contents in files.items():
            (self.root / path).write_text(contents)
        (self.root / "link.py").symlink_to(self.root / "helper.py")

    def test_relationships_point_to_worktree_evidence(self):
        graph = project_map.build(self.root)
        ids = {node["id"] for node in graph["nodes"]}
        self.assertTrue(ids.isdisjoint({"ignored.py", ".env.py", "link.py"}))
        self.assertEqual(graph["entries"][0]["command"], "example")
        by_kind = {e["kind"]: e for e in graph["edges"]}
        self.assertTrue(by_kind["HTTP 请求"]["inferred"])
        self.assertEqual(by_kind["HTTP 请求"]["source"], "screen.ts#load")
        self.assertEqual(by_kind["HTTP 请求"]["target"], by_kind["处理函数"]["source"])
        self.assertEqual(by_kind["调用"]["target"], "helper.py#message")
        line = by_kind["调用"]["line"]
        snippet = project_map.excerpt(self.root, "api.py", line, graph["version"])
        self.assertIn("return message()", snippet["lines"][line - snippet["start"]])
        with self.assertRaises(DesktopError):
            project_map.excerpt(self.root, ".env.py", 1, graph["version"])

    def test_node_context_patch_apply_and_version_change(self):
        graph = project_map.build(self.root)
        node_id = "helper.py#message"
        focus = project_map.focus(graph, node_id, graph["version"])
        new_text = "def renamed():\n    return 'new'\n"
        with patch.object(
            project_agent,
            "structured",
            return_value={
                "reply": "修改函数名",
                "edits": [
                    {"operation": "edit", "path": "helper.py", "content": new_text}
                ],
            },
        ) as model:
            result = project_agent.ask(
                self.root,
                "修改选中的函数",
                [],
                active_file="helper.py",
                graph_context=focus,
                connection=object(),
            )
        self.assertIn("return message()", model.call_args.args[0])
        self.assertEqual(result["context"]["graph"]["id"], node_id)
        self.assertEqual(set(result["files"]), {"helper.py", "api.py"})
        self.assertIn("def message()", (self.root / "helper.py").read_text())
        project_agent.apply(self.root, result["proposal"])
        changed = project_map.build(self.root)
        self.assertNotEqual(graph["version"], changed["version"])
        self.assertIn("helper.py#renamed", {n["id"] for n in changed["nodes"]})
        with self.assertRaises(DesktopError) as error:
            project_map.focus(changed, node_id, graph["version"])
        self.assertEqual(error.exception.status, 409)
