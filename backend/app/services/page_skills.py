import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

import yaml

from app.services.github import DesktopError

ROOT = Path(__file__).resolve().parents[3] / "skills" / "pages"
ROUTES = {
    "/": "github-repositories",
    "/local": "local-library",
    "/new": "create-repository",
    "/import": "import-repository",
    "/settings": "workbench-settings",
    "/local/[id]": "checkout-details",
    "/local/[id]/map": "checkout-map",
    "/local/[id]/editor": "checkout-editor",
    "/local/[id]/agent": "project-assistant",
}
TOOLS = {
    "answer": "回答问题",
    "navigate": "前往工作台页面",
    "list_github": "搜索 GitHub 仓库",
    "list_local": "搜索本地仓库",
    "inspect": "读取 Git 状态",
    "changes": "查看工作区更改",
    "history": "打开提交图",
    "file_diff": "读取文件差异",
    "open_repo": "打开仓库详情",
    "open_editor": "打开编辑器",
    "project_agent": "打开项目 Agent",
    "task": "委派只读项目调查",
    "handoff_project": "交给项目 Agent",
    "create": "填写新建仓库信息",
    "draft_repo": "起草仓库信息与 README",
    "preview_readme": "预览 README",
    "clone": "选择克隆位置",
    "import_local": "导入本地目录",
    "clone_root": "设置克隆目录",
    "switch": "切换分支",
    "pull": "拉取更新",
    "account": "管理 GitHub 账号",
    "project_read": "读取项目文件",
    "project_propose": "生成修改补丁",
    "project_apply": "应用已预览的补丁",
    "project_review": "核对待提交的文件与差异",
    "project_run": "确认后在离线副本中执行命令",
    "project_test": "确认后运行测试或构建",
    "project_commit": "确认后提交所选文件",
    "project_push": "确认后推送当前分支",
    "tool_status": "检测本机开发工具",
    "agent_settings": "打开 Agent 配置",
}
DELIVERY_TOOLS = {"project_review", "project_test", "project_commit", "project_push"}
PROJECT_TOOLS = {
    "project_read",
    "project_propose",
    "project_apply",
    "project_run",
    *DELIVERY_TOOLS,
}


@dataclass
class PageSkill:
    path: str
    name: str
    title: str
    description: str
    instructions: str
    tools: list[str]
    version: str
    params: dict[str, str]

    def available(self, agent: str) -> list[str]:
        return [k for k in self.tools if (k in PROJECT_TOOLS) == (agent == "project")]

    def check(self, version: str, tool: str | None = None, *, agent: str | None = None):
        if version != self.version:
            raise DesktopError("当前页面技能已更新，请刷新技能后重试。", 409)
        if tool and tool not in (self.available(agent) if agent else self.tools):
            raise DesktopError("当前页面没有这项 Agent 工具。", 403)

    def view(self) -> dict:
        return {
            "path": self.path,
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "version": self.version,
            "tools": [
                {
                    "id": key,
                    "label": TOOLS[key],
                    "agent": "project" if key in PROJECT_TOOLS else "workbench",
                }
                for key in self.tools
            ],
        }


def load(path: str) -> PageSkill:
    path = path.rstrip("/") or "/"
    parts = path.split("/")
    for pattern, name in ROUTES.items():
        segments = pattern.split("/")
        if len(segments) != len(parts):
            continue
        params = {}
        for value, segment in zip(parts, segments):
            if segment == "[id]":
                decoded = unquote(value)
                if not re.fullmatch(r"-?[1-9]\d*", decoded):
                    break
                params["id"] = decoded
            elif segment != value:
                break
        else:
            try:
                raw = (ROOT / name / "SKILL.md").read_text(encoding="utf-8-sig")
                header = re.match(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", raw, re.S)
                if not header:
                    raise ValueError
                meta = yaml.safe_load(header[1])
                body = raw[header.end() :].strip()
                declared = meta["allowed-tools"]
                tools = declared.split() if isinstance(declared, str) else declared
                # Older running servers reload this file too. Only advertise
                # delivery actions when the server implements the endpoints.
                for field, permitted in (
                    ("delivery-tools", DELIVERY_TOOLS),
                    ("task-tools", {"project_run"}),
                ):
                    value = meta.get(field, "")
                    if not value:
                        continue
                    if name != "project-assistant" or not isinstance(value, str):
                        raise ValueError
                    extra = value.split()
                    if not set(extra) <= permitted:
                        raise ValueError
                    tools = tools + extra
                if (
                    meta["name"] != name
                    or not isinstance(meta["description"], str)
                    or not body.startswith("# ")
                    or not isinstance(tools, list)
                    or not tools
                    or any(not isinstance(k, str) or k not in TOOLS for k in tools)
                ):
                    raise ValueError
            except (OSError, TypeError, KeyError, ValueError, yaml.YAMLError):
                raise DesktopError(
                    f"无法加载页面技能 {name}，请检查 SKILL.md。", 503
                ) from None
            title = body.strip().splitlines()[0].removeprefix("# ")
            return PageSkill(
                path,
                name,
                title,
                meta["description"],
                body.strip(),
                tools,
                hashlib.sha256(raw.encode()).hexdigest()[:16],
                params,
            )
    raise DesktopError("此页面没有注册 Agent 技能。", 404)
