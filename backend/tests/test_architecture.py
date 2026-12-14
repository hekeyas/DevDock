import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.services import (
    map_agent,
    map_evidence,
    page_skills,
    project_map,
    repository_links,
)
from app.services.project_preferences import ProjectPreferences


class ArchitectureTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def repo(self, name, files):
        root = self.root / name
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        for path, source in files.items():
            (root / path).parent.mkdir(exist_ok=True, parents=True)
            (root / path).write_text(source)
        return root

    def test_navigation_and_shared_resource_survive_same_directory(self):
        root = self.repo(
            "site",
            {
                "index.html": '<title>Home</title><a href="post.html">Post</a><link rel="stylesheet" href="site.css">',
                "post.html": '<a href="index.html">Home</a><link rel="stylesheet" href="site.css">',
                "site.css": "body {}",
            },
        )
        view = project_map.build(root)["architecture"]
        self.assertEqual(len(view["nodes"]), 3)
        self.assertEqual(len(view["links"]), 4)
        self.assertEqual(sum(e["type"] == "页面跳转" for e in view["links"]), 2)
        self.assertTrue(all(len(f["steps"]) == 1 for f in view["flows"]))

    def test_http_flow_joins_by_symbol_not_by_file(self):
        root = self.repo(
            "app",
            {
                "client.ts": "export function load() {return fetch('/items')}",
                "api.py": "from helper import query\nfrom fastapi import FastAPI\napp = FastAPI()\n@app.get('/items')\ndef items():\n    return query()\ndef unrelated():\n    return query()",
                "helper.py": "def query():\n    return []",
            },
        )
        view = project_map.build(root)["architecture"]
        steps = view["flows"][0]["steps"]
        self.assertEqual([s["kind"] for s in steps], ["HTTP 请求", "处理函数", "调用"])
        self.assertEqual(steps[-1]["source"], "api.py#items")
        self.assertTrue(steps[0]["inferred"])
        self.assertEqual(
            {e["type"] for e in view["links"] if e["target"] == "static:helper.py"},
            {"调用", "导入"},
        )
        self.assertTrue(any(e["source"] == e["target"] for e in view["links"]))

    def test_semantic_projection_keeps_static_facts_and_requires_both_ends(self):
        root = self.repo(
            "shop",
            {
                "orders.py": "from stock import reserve\nreserve()",
                "stock.py": "def reserve(): pass",
                "ui/item.ts": "export const price = 2",
                "other.py": "x=1",
            },
        )
        graph = project_map.build(root)

        def model(prompt, *args, tools, **kwargs):
            self.assertIsNone(tools)
            packet = json.loads(prompt.splitlines()[-1])[map_evidence.SOURCE_KEY]
            order = dict(
                title="订单",
                text="下单",
                evidence=packet["orders.py"].splitlines()[1].split()[0],
            )
            stock = dict(
                title="库存", text="预留库存", evidence=packet["stock.py"].split()[0]
            )
            ui = packet["ui/item.ts"].split()[0]

            def edge(source, target):
                return ["订单", "库存", source, target, "调用", "预留", "下单预留库存"]

            return dict(
                purpose=order,
                flow=["订单", "库存"],
                areas=[
                    dict(order, code="订单", group="交易", members=[ui]),
                    dict(stock, code="库存", group="交易", members=[]),
                ],
                connections=[
                    edge(order["evidence"], stock["evidence"]),
                    edge(order["evidence"], ui),
                    edge("E999", stock["evidence"]),
                ],
            )

        with patch.object(map_agent.agent_model, "structured", side_effect=model):
            report = map_agent.analyze(
                root,
                graph,
                ProjectPreferences(),
                object(),
                page_skills.load("/local/1/map"),
            )
        self.assertEqual(len(report["connections"]), 1)
        self.assertEqual(report["rejected"], 2)
        self.assertEqual(report["areas"][0]["files"], ["orders.py", "ui/item.ts"])
        self.assertEqual(len(report["architecture"]["nodes"]), 3)
        self.assertEqual(
            {e["provenance"] for e in report["architecture"]["links"]}, {"AI", "静态"}
        )
        self.assertEqual(
            len(report["architecture"]["links"]),
            len(graph["architecture"]["links"]) + 1,
        )

    def test_local_package_dependencies_are_directional_and_unambiguous(self):
        repos = []

        def add(name, files):
            root = self.repo(name, files)
            repos.append(dict(id=len(repos) + 1, full_name=name, directory=str(root)))

        add(
            "client",
            {
                "app/package.json": '{"dependencies":{"@local/store":"*"}}',
                "pyproject.toml": '[project]\ndependencies=["My_sdk>=1.0"]',
            },
        )
        add(
            "server",
            {
                "package.json": '{"name":"@local/store"}',
                "pyproject.toml": '[project]\nname="my-sdk"',
            },
        )
        result = repository_links.related(2, repos)
        self.assertEqual(
            {e["package"] for e in result["links"]}, {"@local/store", "my-sdk"}
        )
        self.assertTrue(
            all(
                e["source"]["id"] == 1 and e["target"]["id"] == 2
                for e in result["links"]
            )
        )
        add("duplicate", {"package.json": '{"name":"@local/store"}'})
        self.assertEqual(
            [e["package"] for e in repository_links.related(1, repos)["links"]],
            ["my-sdk"],
        )
