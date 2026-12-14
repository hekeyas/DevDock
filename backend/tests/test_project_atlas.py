from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import subprocess
import json

from app.services import project_map, map_agent, map_evidence, page_skills
from app.services.errors import DesktopError
from app.services.project_preferences import ProjectPreferences


class ProjectAtlasTest(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.home = "src/pages/shop/index.vue"
        self.other = "src/pages/news/index.vue"
        self.detail = "src/pages/shop/[item].vue"
        self.card = "src/components/Card.vue"
        for path, source in {
            self.home: '<script setup lang="ts">\nimport Card from "~/components/Card.vue"\nconst go = (id: string) => router.push(`/shop/${id}`)\n</script>\n<template>\n<Card/>\n</template>',
            self.detail: "<template><div>Item</div></template>",
            self.other: "<template><div>News</div></template>",
            self.card: "<template><p>Card</p></template>" + " " * 51000,
        }.items():
            dest = self.root / path
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_text(source)
        self.graph = project_map.build(self.root)
        self.skill = page_skills.load("/local/1/map")

    def test_vue_template_and_navigation_point_to_original_source(self):
        self.assertEqual(self.graph["languages"]["Vue"], 4)
        self.assertEqual(self.graph["overview"]["project_type"], "Vue 前端")
        observed = {
            (e["kind"], e["target"], e["line"])
            for e in self.graph["edges"]
            if e["source"] == self.home
        }
        self.assertIn(("使用组件", self.card, 6), observed)
        self.assertIn(("页面跳转", self.detail, 3), observed)
        self.assertEqual(
            project_map.excerpt(self.root, self.card, 1, self.graph["version"])[
                "start"
            ],
            1,
        )

    def test_evidence_respects_area_and_preserves_original_line_numbers(self):
        def model(prompt, *args, tools, **kwargs):
            self.assertIsNone(tools)
            context = json.loads(prompt.splitlines()[-1])
            packet = context[map_evidence.SOURCE_KEY]
            if context["范围"] == "src/pages/shop":
                self.assertEqual(set(packet), {self.home, self.detail})
            else:
                self.assertEqual(
                    set(packet), {self.home, self.detail, self.other, self.card}
                )
            card_row = next(
                row for row in packet[self.home].splitlines() if "<Card/>" in row
            )
            n = {
                "title": "商店",
                "text": "展示卡片",
                "evidence": card_row.split()[0],
            }
            return {
                "purpose": n,
                "areas": [dict(n, code="A", group="", members=[])],
                "flow": ["A"],
            }

        with patch.object(map_agent.agent_model, "structured", side_effect=model):

            def run(area):
                return map_agent.analyze(
                    self.root,
                    self.graph,
                    ProjectPreferences(),
                    object(),
                    self.skill,
                    area,
                )

            scoped = run("src/pages/shop")
            self.assertEqual(set(scoped["files"]), {self.home, self.detail})
            self.assertEqual(scoped["purpose"]["line"], 6)
            self.assertEqual(len(run("")["files"]), 4)
            with self.assertRaises(DesktopError):
                run("unknown")
