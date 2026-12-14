import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.services import map_agent, page_skills, project_map
from app.services.project_preferences import ProjectPreferences


class SourceIndexTest(unittest.TestCase):
    def build(self, files):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        for path, source in files.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(source)
        return project_map.build(self.root)

    def test_no_framework_needed_to_find_evidence_or_generate_a_report(self):
        graph = self.build(
            {
                "README.md": "# Demo\n\n批量转换文档。",
                "src/main.rs": "// 读取上传文件\nmod convert;\nfn main(){convert::run()}",
                "src/convert.rs": "/// 转换文档\npub fn run(){}",
                "src/.env": "ignored",
                "settings.yml": "ignored",
                "assets/banner.bin": "ignored",
            }
        )
        self.assertEqual(graph["files"], 2)
        self.assertEqual(graph["languages"]["Rust"], 2)
        self.assertEqual(graph["source_clues"]["summary"]["text"], "批量转换文档。")
        (link,) = graph["source_clues"]["links"]
        self.assertEqual(
            (link["source"], link["target"]), ("src/main.rs", "src/convert.rs")
        )
        self.assertIn("推断", link["label"])
        self.assertEqual(link["evidence"], [dict(path="src/main.rs", line=2)])

        def model(prompt, schema, *, tools, **kwargs):
            self.assertIsNone(tools)
            self.assertIn("读取上传文件", prompt)
            self.assertIn("转换文档", prompt)
            self.assertIn("convert::run()", prompt)
            note = dict(title="转换文档", text="读取并转换文档", evidence="E1")
            return dict(
                purpose=note,
                areas=[dict(note, code="A", group="", members=[])],
                connections=[],
                flow=["A"],
            )

        with patch.object(map_agent.agent_model, "structured", side_effect=model):
            report = map_agent.analyze(
                self.root,
                graph,
                ProjectPreferences(),
                object(),
                page_skills.load("/local/1/map"),
            )
        self.assertEqual(set(report["files"]), {"src/main.rs", "src/convert.rs"})

    def test_parser_failure_keeps_other_languages_and_is_retried(self):
        with (
            patch.object(project_map.java_map, "JAVA", None),
            patch.object(
                project_map, "TS_SCRIPT", Path(__file__).with_suffix(".missing.cjs")
            ),
        ):
            graph = self.build(
                {
                    "Check.java": "class Check { public void run(){} }",
                    "main.ts": "export function main(){}",
                    "helper.py": "def run(): pass",
                }
            )
        self.assertEqual(len(graph["warnings"]), 2)
        self.assertEqual(graph["files"], 3)
        self.assertIn("helper.py#run", {n["id"] for n in graph["nodes"]})
        self.assertEqual(len(graph["source_clues"]["items"]), 3)
        restored = project_map.build(self.root)
        self.assertFalse(restored["warnings"])
        self.assertNotEqual(graph["version"], restored["version"])
        self.assertIn("Check.java#Check.run", {n["id"] for n in restored["nodes"]})

    def test_mixed_source_and_repeated_names(self):
        graph = self.build(
            {
                "app/process.kt": "import company.Stock\nfun run(){}",
                "company/Stock.kt": "// 管理库存\nclass Stock {}",
                "a/lib.rb": "class Tool\nend",
                "b/lib.rb": "class Other\nend",
                "service.rb": "require 'lib'",
                "user/User.cs": "public class User {}",
                "main.go": "package main\nfunc main() {}",
                "src/another.php": "<?php echo 1;",
            }
        )
        self.assertEqual(graph["files"], 8)
        self.assertEqual(len(graph["source_clues"]["items"]), 8)
        self.assertEqual(
            [(e["source"], e["target"]) for e in graph["edges"]],
            [("app/process.kt", "company/Stock.kt")],
        )
        self.assertFalse(any(e["kind"] == "调用" for e in graph["edges"]))
        self.assertTrue(graph["overview"]["modules"])

    def test_no_automatic_link_for_similar_names(self):
        graph = self.build(
            {
                "aa/Report.swift": "struct Report {}",
                "bb/ReportService.swift": "class ReportService {}",
            }
        )
        self.assertFalse(graph["source_clues"]["links"])
        self.assertEqual(len(graph["source_clues"]["items"]), 2)
