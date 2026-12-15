"""Map a natural-language workbench request onto DevDock's existing operations."""

import json
from pathlib import Path

from app.services import (
    agent_settings,
    github,
    local_git,
    local_tools,
    repository_draft,
)
from app.services.agent_files import allowed as allowed_project_file
from app.services.page_skills import TOOLS, PageSkill
from app.services.agent_tools import Tool, Toolset
from app.services.agent_model import TEXT, structured

LOCAL_ACTIONS = {
    "inspect",
    "changes",
    "history",
    "file_diff",
    "open_repo",
    "open_editor",
    "project_agent",
    "handoff_project",
    "switch",
    "pull",
}


def plan(
    message: str,
    history: list[dict],
    items: list[dict],
    root: str,
    skill: PageSkill,
    active_file: str | None = None,
    connection=None,
    delegate=None,
) -> dict:
    inventory = [
        {"id": str(row["id"]), "name": row["full_name"], "status": row["status"]}
        for row in items
    ]
    allowed = [name for name in skill.available("workbench") if name != "task"]
    pinned = next(
        (
            row
            for row in items
            if str(row["id"]) == skill.params.get("id") and row["status"] == "ready"
        ),
        None,
    )

    def observe(kind, argument):
        intent = {
            "reply": "",
            "action": kind,
            "target": skill.params.get("id", "") or argument,
            "value": argument,
            "visibility": "private",
        }
        result = resolve(intent, skill, items, root, message, active_file, connection)
        return result["facts"]

    descriptions = {
        "list_local": "按名称筛选本地仓库，argument 是关键词，可留空。",
        "tool_status": "检测本机开发工具，argument 留空。",
        "inspect": "获取仓库的实际分支、提交及更改数量，argument 为目标仓库 id，当前仓库可留空。",
        "file_diff": "读取当前仓库某个文件的差异，argument 是相对路径。",
    }
    bindings = {
        name: Tool(desc, lambda value, name=name: observe(name, value))
        for name, desc in descriptions.items()
        if name in allowed and (name != "file_diff" or pinned)
    }
    delegation = {}
    if delegate and pinned and "task" in skill.available("workbench"):

        def task(brief):
            if delegation or not brief.strip():
                raise github.DesktopError("每轮可委派一个明确的只读项目任务。", 422)
            delegation["repo"] = pinned["full_name"]
            result = delegate(pinned["id"], brief)
            delegation.update(
                files=result["files"], calls=result["calls"], map=result.get("map")
            )
            return {"report": result["reply"][:6000], "files": result["files"]}

        bindings["task"] = Tool(
            "委派当前仓库的项目 Agent 独立查阅源码。argument 为具体的只读问题；接收报告后综合回答。",
            task,
        )
    tools = Toolset(bindings)

    connection = connection or agent_settings.load()
    intent = structured(
        "你是 DevDock 工作台 Agent。根据当前页面技能选择一个已注册的工具。请求属于其他页面时，"
        "用 navigate（value 为 github、local、new、import 或 settings）前往对应页面。行动尚未执行。"
        "本地仓库以 target 指定 id，当前仓库由路由确定。clone.target 是 GitHub 地址，import_local.target 是用户给出的目录，"
        "create 的 target/value 为名称/简介。switch、file_diff 或搜索使用 value。"
        "没有参数填空字符串。默认私有。按用户语言回答。下面是当前页面技能和工具。\n"
        + "可以先调用只读工具，依据返回结果继续查询或回答。读代码时可用 task。修改、测试、构建、提交、推送请求优先用 handoff_project 交给项目 Agent，由用户在对话中核对和执行。\n"
        + skill.instructions
        + "\n"
        + json.dumps(
            {
                "页面": skill.path,
                "工具": {k: TOOLS[k] for k in allowed},
                "当前记录": skill.params,
                "当前文件": active_file,
                "本机仓库": inventory[:250] if set(allowed) & LOCAL_ACTIONS else [],
                "请求": message,
            },
            ensure_ascii=False,
        ),
        {
            "reply": TEXT,
            "action": {"type": "string", "enum": allowed},
            "target": TEXT,
            "value": TEXT,
            "visibility": {"type": "string", "enum": ["private", "public"]},
        },
        connection=connection,
        history=history,
        continuity=(str(root), skill.path),
        tools=tools,
    )
    result = resolve(intent, skill, items, root, message, active_file, connection)
    result["context"] = {"calls": tools.calls}
    if delegation:
        result["context"]["delegation"] = delegation
    return result


def resolve(intent, skill, items, root, message, active_file, connection):
    allowed = [name for name in skill.available("workbench") if name != "task"]
    kind, target, value = (
        intent["action"],
        intent["target"].strip(),
        intent["value"].strip(),
    )
    if kind not in allowed:
        raise github.DesktopError("当前页面没有这项 Agent 工具。", 403)
    result = {"reply": intent["reply"], "facts": [], "action": None}
    if kind == "answer":
        return result
    if kind in {"list_local", "list_github"}:
        rows = items if kind == "list_local" else github.repositories()
        matches = [
            row for row in rows if value.casefold() in row["full_name"].casefold()
        ]
        result["facts"] = [row["full_name"] for row in matches[:35]] or [
            "没有匹配的仓库。"
        ]
        if len(matches) > 35:
            result["facts"].append(f"共 {len(matches)} 个匹配仓库。")
        result["action"] = {"kind": kind, "value": value}
        return result
    action = {
        "kind": kind,
        "target": target,
        "value": value,
        "visibility": intent["visibility"],
    }
    if kind == "navigate":
        dest = {
            "github": "/",
            "local": "/local",
            "new": "/new",
            "import": "/import",
            "settings": "/settings",
        }.get(value)
        if not dest:
            return {
                **result,
                "reply": "可以前往 GitHub 仓库、本地仓库、新建仓库、导入仓库或设置。",
            }
        action["href"] = dest
    elif kind == "agent_settings":
        action["href"] = "/settings?tab=agents"
    elif kind == "tool_status":
        result["facts"] = [
            f"{name} · {binary or '未找到可执行文件'}"
            for name, binary in local_tools.paths().items()
        ]
        return result
    elif kind == "draft_repo":
        action["draft"] = repository_draft.generate(
            message, target[:100], value[:350], connection=connection
        )
    if kind in LOCAL_ACTIONS:
        if skill.path.startswith("/local/"):
            target = skill.params["id"]
        row = next((row for row in items if str(row["id"]) == target), None)
        if not row:
            return {
                **result,
                "reply": "请指定一个本地仓库。",
                "facts": [r["full_name"] for r in items[:20]],
            }
        action["id"] = row["id"]
        action["target"] = row["full_name"]
        if kind == "handoff_project":
            if row["status"] != "ready":
                raise github.DesktopError("请等待工作区准备就绪。", 409)
            action["handoff"] = {
                "repo_id": row["id"],
                "task": message,
                "source_page": skill.path,
                "file": active_file if skill.name == "checkout-editor" else None,
            }
        if kind == "file_diff":
            if not allowed_project_file(value):
                raise github.DesktopError("请选择仓库中可读的项目文件。", 422)
            diff = local_git.file_diff(Path(row["directory"]), value)
            result["facts"] = (
                [diff["message"]]
                if diff["message"]
                else [s["label"] + "\n" + s["patch"][:4000] for s in diff["sections"]]
            )
        if kind in {"inspect", "switch"}:
            if row["status"] != "ready":
                raise github.DesktopError("请等待仓库准备就绪。", 409)
            state = local_git.details(Path(row["directory"]))
            if kind == "inspect":
                result["facts"] = [
                    f"当前分支 {state['branch']}，共 {state['change_count']} 项更改。",
                    "分支 · " + ", ".join(b["name"] for b in state["branches"]),
                ]
                result["facts"].extend(
                    f"{c['code']}  {c['path']}" for c in state["changes"][:15]
                )
                result["facts"].extend(
                    c["sha"][:7] + "  " + c["subject"] for c in state["commits"][:5]
                )
                return result
            else:
                ref = next(
                    (b for b in state["branches"] if value in (b["ref"], b["name"])),
                    None,
                )
                if not ref:
                    return {
                        **result,
                        "reply": "请选择仓库中已有的分支。",
                        "facts": [b["name"] for b in state["branches"]],
                    }
                action.update(
                    ref=ref["ref"],
                    value=ref["name"],
                    expected="" if state["detached"] else state["branch"],
                )
    elif kind == "clone" and target and not local_git.github_name(target):
        return {**result, "reply": "请提供 GitHub 仓库的 owner/repo 或完整地址。"}
    elif kind == "clone_root":
        result["facts"] = [root]
    result["action"] = action
    return result
