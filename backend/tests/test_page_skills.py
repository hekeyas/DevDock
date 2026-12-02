import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.api import desktop
from app.services import github, local_tools, page_skills, workbench_agent


class PageSkillsTests(unittest.TestCase):
    def test_settings_agent_uses_the_same_tool_detection_as_the_page(self):
        settings = page_skills.load("/settings")
        intent = {
            "action": "tool_status",
            "reply": "",
            "target": "",
            "value": "",
            "visibility": "private",
        }
        with (
            patch.object(workbench_agent, "structured", return_value=intent),
            patch.object(
                local_tools,
                "paths",
                return_value={"codex": "/test/codex", "code-server": None},
            ),
        ):
            answer = workbench_agent.plan("查看本机工具", [], [], "/tmp", settings)
            self.assertIn(desktop.settings_tools()["codex"], answer["facts"][0])
            self.assertIn("未找到", answer["facts"][1])
            self.assertIsNone(answer["action"])

    def test_every_content_route_has_a_distinct_skill(self):
        pages = Path(__file__).resolve().parents[2] / "frontend/src/app"
        routes = {
            "/" + p.parent.relative_to(pages).as_posix().strip(".")
            for p in pages.rglob("page.tsx")
            if "redirect(" not in p.read_text()
        }
        self.assertEqual(set(page_skills.ROUTES), routes)
        self.assertEqual(len(routes), len(set(page_skills.ROUTES.values())))
        for route, name in page_skills.ROUTES.items():
            path = route.replace("[id]", "7")
            skill = page_skills.load(path)
            self.assertEqual(skill.name, name)
            self.assertTrue(skill.instructions and skill.description and skill.tools)

    def test_stale_or_foreign_tool_is_rejected_before_action(self):
        create = page_skills.load("/new")
        local = page_skills.load("/local/-7")
        for version, tool, status in (
            (create.version, "switch", 403),
            (local.version, "preview_readme", 409),
        ):
            with self.assertRaises(github.DesktopError) as error:
                desktop.check_tool(
                    desktop.PageToolRequest(page="/new", version=version, tool=tool)
                )
            self.assertEqual(error.exception.status, status)
        intent = {
            "action": "switch",
            "target": "-7",
            "value": "dev",
            "visibility": "private",
            "reply": "",
        }
        with (
            patch.object(workbench_agent, "structured", return_value=intent) as model,
            self.assertRaises(github.DesktopError),
        ):
            workbench_agent.plan("切换分支", [], [], "/tmp", create)
        prompt, schema = model.call_args.args
        self.assertIn(create.instructions, prompt)
        self.assertNotIn("switch", schema["action"]["enum"])
        self.assertIn("preview_readme", schema["action"]["enum"])
        with self.assertRaises(github.DesktopError):
            page_skills.load("/local/../../new")

    def test_project_handoff_uses_the_current_repository_and_original_request(self):
        editor = page_skills.load("/local/-7/editor")
        project = page_skills.load("/local/-7/agent")
        row = {"id": -7, "status": "ready", "full_name": "fixture/sample"}
        intent = {
            "action": "handoff_project",
            "target": "123",
            "value": "invented instructions",
            "visibility": "private",
            "reply": "交接",
        }
        task = "请解释我打开的文件"
        with patch.object(workbench_agent, "structured", return_value=intent):
            action = workbench_agent.plan(
                task, [], [row], "/tmp", editor, active_file="demo.md"
            )["action"]
        self.assertEqual(
            action["handoff"],
            {
                "repo_id": -7,
                "task": task,
                "source_page": editor.path,
                "file": "demo.md",
            },
        )
        for tool in project.view()["tools"]:
            self.assertIn(tool["id"], project.available(tool["agent"]))
        self.assertNotIn("project_apply", project.available("workbench"))
        for source in ("/new", "/local/123/editor", "/local/-7"):
            with self.assertRaises(github.DesktopError) as error:
                desktop.project_request(
                    -7,
                    desktop.PageAgentRequest(
                        message=task,
                        page=project.path,
                        version=project.version,
                        source_page=source,
                        active_file="demo.md",
                    ),
                )
            self.assertEqual(error.exception.status, 409)

    def test_skill_metadata_supports_yaml_lists_and_rejects_unregistered_tools(self):
        with (
            TemporaryDirectory() as temp,
            patch.object(page_skills, "ROOT", Path(temp)),
        ):
            name = "create-repository"
            folder = Path(temp) / name
            folder.mkdir()
            path = folder / "SKILL.md"
            source = "---\nname: create-repository\ndescription: >\n  当前页面说明\nallowed-tools:\n  - answer\n---\n# 新建仓库\n"
            path.write_text(source, encoding="utf-8-sig")
            self.assertEqual(page_skills.load("/new").tools, ["answer"])
            path.write_text(source.replace("- answer", "- unknown"))
            with self.assertRaises(github.DesktopError) as error:
                page_skills.load("/new")
            self.assertEqual(error.exception.status, 503)
