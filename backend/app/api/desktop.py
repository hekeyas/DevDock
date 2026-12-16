import hashlib
import asyncio
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.db.models import ChatExchange, DesktopSetting, GitCheckout
from app.db.session import Session
from app.services import (
    agent_model,
    agent_progress,
    model_catalog,
    chat_context,
    project_preferences,
    github,
    local_git,
    local_tools,
    page_skills,
    project_agent,
    project_delivery,
    deployment,
    local_release,
    project_map,
    map_agent,
    map_edits,
    repository_draft,
    repository_links,
    workbench_agent,
)
from app.services.agent_graph import TaskMap
from app.services.agent_retrieval import RADIUS, Retrieval
from app.services.directory_picker import pick_directory
from app.services.editor import editor
from app.services.github import DesktopError

login = github.DeviceLogin(on_authorized=lambda: github.set_connection("device"))
auth_actions = asyncio.Lock()
LOOPBACK = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", re.I)


def local_client(request: Request, response: Response):
    # The Next.js proxy forwards the original Host. A browser on another origin
    # cannot set this custom header without a successful CORS preflight.
    for host in (
        request.headers.get("host", ""),
        request.headers.get("x-forwarded-host"),
    ):
        if host is not None and not LOOPBACK.fullmatch(host):
            raise DesktopError("请在本机打开 DevDock。", 403)
    origin = request.headers.get("origin")
    if origin and origin not in {
        f"http://{host}:{port}"
        for host in ("localhost", "127.0.0.1", "[::1]")
        for port in (3100, 8100)
    }:
        raise DesktopError("请从本机 DevDock 页面发起操作。", 403)
    if request.headers.get("x-devdock-client") != "desktop":
        raise DesktopError("请通过 DevDock 工作台访问。", 403)
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/api/v1/desktop", tags=["本机仓库"], dependencies=[Depends(local_client)]
)


class CloneRequest(BaseModel):
    github_id: int = Field(gt=0, le=2**63 - 1)
    root: str | None = None


class CreateRepositoryRequest(BaseModel):
    owner: str = Field(min_length=1)
    name: str
    description: str = Field(default="", max_length=350)
    visibility: Literal["private", "public"] = "private"
    auto_init: bool = False
    readme: str | None = Field(default=None, max_length=65536)


class DraftRequest(BaseModel):
    brief: str = Field(min_length=1, max_length=4000)
    name: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=350)


class ReadmeRequest(BaseModel):
    content: str = Field(max_length=65536)


class ImportRequest(BaseModel):
    directory: str = Field(min_length=1)


class BranchRequest(BaseModel):
    ref: str
    expected: str


class AgentTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=3000)


class AgentRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[AgentTurn] = Field(default_factory=list, max_length=8)


class ChatFlags(BaseModel):
    read: bool
    suggest: bool


class ApplyRequest(BaseModel):
    chat_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    position: int | None = Field(default=None, ge=1)
    proposal: str = Field(min_length=1, max_length=100)
    version: str


class DeliveryRequest(BaseModel, extra="forbid"):
    chat_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    position: int = Field(ge=1)
    version: str
    action: Literal["review", "check", "commit", "commit_push", "push"]
    selected: list[str] | None = Field(
        default=None, max_length=project_delivery.MAX_SELECTION
    )
    snapshot: str = Field(default="", max_length=64)
    confirmed: bool = False
    check_id: str = Field(default="", max_length=4096)
    message: str = Field(default="", max_length=240)


class PageAgentRequest(AgentRequest):
    origin_chat: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    origin_position: int | None = Field(default=None, ge=1)
    chat_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    revision: int = Field(default=0, ge=0)
    use_memory: bool = True
    suggest_memory: bool = True
    page: str = Field(max_length=650)
    version: str = Field(max_length=80)
    active_file: str | None = Field(default=None, max_length=2048)
    graph_node: str | None = Field(default=None, max_length=4096)
    graph_feature: str | None = Field(default=None, max_length=128)
    graph_revision: str | None = Field(default=None, max_length=128)
    graph_area: str = Field(default="", max_length=2048)
    graph_version: str | None = Field(default=None, max_length=64)
    source_page: str | None = Field(default=None, max_length=650)


class PageToolRequest(BaseModel):
    page: str = Field(max_length=650)
    version: str
    tool: str


class CloneRootRequest(BaseModel):
    root: str


class BrowseRequest(BaseModel):
    directory: str | None = None


def clone_root(db) -> str:
    saved = db.get(DesktopSetting, "clone_root")
    return saved.value if saved else str(local_git.library())


def checkout_view(row: GitCheckout) -> dict:
    return {
        key: getattr(row, key)
        for key in (
            "id",
            "full_name",
            "directory",
            "visibility",
            "status",
            "message",
            "percent",
        )
    }


def fetch_checkout(db, repo_id: int) -> GitCheckout:
    row = db.get(GitCheckout, repo_id) if 0 < abs(repo_id) < 2**63 else None
    if row is None:
        raise DesktopError("本机还没有这个仓库。", 404)
    return row


def ready_directory(db, repo_id: int) -> Path:
    row = fetch_checkout(db, repo_id)
    if row.status != "ready":
        raise DesktopError("请等待仓库准备就绪。", 409)
    return Path(row.directory)


def lock_checkout(db, repo_id: int):
    if db.get_bind().dialect.name == "postgresql" and not db.scalar(
        select(func.pg_try_advisory_xact_lock(repo_id))
    ):
        raise DesktopError("有其他 Git 操作正在运行，请稍后重试。", 409)


async def track_agent(request: Request):
    key = request.headers.get("x-devdock-run")
    if key and not re.fullmatch(r"[0-9a-f-]{36}", key):
        raise DesktopError("无效运行编号。", 422)
    with agent_progress.track(key):
        yield


@router.get("/agents/progress/{run_id}")
def agent_run_progress(run_id: str):
    return agent_progress.status(run_id)


class RunDecision(BaseModel, extra="forbid"):
    token: str = Field(pattern=r"^[0-9a-f]{32}$")
    choice: Literal["once", "task", "deny"]


@router.post("/agents/progress/{run_id}/decision")
def decide_command(run_id: str, data: RunDecision):
    agent_progress.decide(run_id, data.token, data.choice)
    return {"received": True}


@router.get("/account")
def account():
    return github.account()


@router.post("/auth/start")
async def start_login():
    async with auth_actions:
        return login.start()


@router.get("/auth/status")
async def login_status():
    return login.snapshot()


@router.post("/auth/cancel")
async def cancel_login():
    async with auth_actions:
        await login.cancel()
        return login.snapshot()


@router.post("/auth/logout")
async def logout():
    async with auth_actions:
        await login.cancel()
        github.set_connection("disconnected")
        return {"login": None, "disconnected": True}


@router.post("/auth/reconnect")
async def reconnect():
    async with auth_actions:
        await login.cancel()
        return await asyncio.to_thread(github.connect_system_account)


@router.get("/repositories")
def repositories():
    return github.repositories()


@router.post("/repositories", status_code=201)
async def create_repository(data: CreateRepositoryRequest):
    async with auth_actions:
        return await asyncio.to_thread(github.create_repository, **data.model_dump())


@router.post("/repositories/draft")
def generate_draft(data: DraftRequest):
    return repository_draft.generate(**data.model_dump())


@router.get("/agents/page-skill")
def page_skill(path: str):
    return page_skills.load(path).view()


@router.post("/agents/check-tool")
def check_tool(data: PageToolRequest):
    page_skills.load(data.page).check(data.version, data.tool, agent="workbench")
    return {"available": True}


def conversation_scope(repo_id):
    if repo_id is None:
        return "workbench:" + (github.account().get("login") or "")
    with Session() as db:
        fetch_checkout(db, repo_id)
    return f"project:{repo_id}"


@router.get("/agents/chats")
def list_chats(repo_id: int | None = None):
    scope = conversation_scope(repo_id)
    with Session() as db:
        return chat_context.listing(db, scope)


@router.post("/agents/chats")
def create_chat(repo_id: int | None = None):
    scope = conversation_scope(repo_id)
    with Session.begin() as db:
        return chat_context.create(db, scope)


@router.get("/agents/chats/{chat_id}")
def get_chat(chat_id: str, repo_id: int | None = None):
    scope = conversation_scope(repo_id)
    with Session() as db:
        return chat_context.turns(db, scope, chat_id)


@router.put("/checkouts/{repo_id}/agent/chats/{chat_id}/flags")
def update_chat_flags(repo_id: int, chat_id: str, flags: ChatFlags):
    with Session.begin() as db:
        chat = chat_context.find(db, f"project:{repo_id}", chat_id)
        chat.use_memory, chat.suggest_memory = flags.read, flags.suggest
    return flags


@router.post("/checkouts/{repo_id}/agent/memories/{chat_id}/{position}")
def accept_memory(repo_id: int, chat_id: str, position: int):
    with Session.begin() as db:
        chat_context.find(db, conversation_scope(repo_id), chat_id)
        exchange = db.get(ChatExchange, (chat_id, position), with_for_update=True)
        candidate = json.loads(exchange.response).get("candidate") if exchange else None
        if not candidate:
            raise DesktopError("此回复没有记忆建议。", 404)
        response = json.loads(exchange.response)
        if not response.get("accepted"):
            project_preferences.remember(db, repo_id, candidate, chat_id)
            exchange.response = json.dumps(
                {**response, "accepted": True}, ensure_ascii=False
            )
    return {"saved": True}


@router.post("/agents/workbench", dependencies=[Depends(track_agent)])
def workbench_request(data: PageAgentRequest):
    skill = page_skills.load(data.page)
    skill.check(data.version)
    library = checkouts()
    connection = model_catalog.read().connection()

    def delegate(repo_id, brief):
        # The checkout is bound by the page route; the model cannot supply a path or ID.
        with Session() as db:
            root = ready_directory(db, repo_id)
            prefs = project_preferences.read(db, repo_id)
        child_skill = page_skills.load(f"/local/{repo_id}/agent")
        return project_agent.ask(
            root,
            "用户请求：" + data.message + "\n只读子任务：" + brief,
            [],
            child_skill,
            data.active_file if skill.name == "checkout-editor" else None,
            skill.path,
            prefs,
            model_catalog.read().connection(prefs.profile),
            use_memory=data.use_memory,
            suggest_memory=False,
            read_only=True,
            task_map=task_context(repo_id, root)[0],
        )

    def execute(history):
        return workbench_agent.plan(
            message=data.message,
            history=history,
            active_file=data.active_file,
            items=library["items"],
            root=library["root"],
            skill=skill,
            connection=connection,
            delegate=delegate,
        )

    if data.chat_id:
        return chat_context.run(conversation_scope(None), data, execute, connection)
    return execute([turn.model_dump() for turn in data.history])


@router.get("/checkouts/{repo_id}/map/repositories")
def related_repositories(repo_id: int):
    with Session() as db:
        ready_directory(db, repo_id)
        rows = db.scalars(select(GitCheckout).where(GitCheckout.status == "ready"))
        repos = [checkout_view(row) for row in rows]
    return repository_links.related(repo_id, repos)


@router.get("/checkouts/{repo_id}/map")
def checkout_map(repo_id: int):
    with Session() as db:
        root = ready_directory(db, repo_id)
    index = project_map.build(root)
    try:
        report = read_map_report(repo_id, index["version"], "", index=index)
    except DesktopError:
        # A missing model profile must not prevent local source browsing.
        # The agent endpoint presents the configuration error separately.
        report = None
    return map_agent.with_features(index, report)


class DeploymentScan(BaseModel, extra="forbid"):
    version: str = Field(pattern=r"^[a-f0-9]{24}$")
    goal: str = Field(default="", max_length=600)


class DeploymentChoice(BaseModel, extra="forbid"):
    plan_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    target: int = Field(ge=0, le=7)
    port: str = Field(default="", pattern=r"^(?:[1-9][0-9]{3,4})?$")


class DeploymentStart(DeploymentChoice):
    ticket: str = Field(pattern=r"^[a-f0-9]{40}$")
    confirmed: Literal[True]
    values: dict[str, SecretStr] = Field(default_factory=dict, max_length=24)


def deployment_state(repo_id):
    with Session() as db:
        root = ready_directory(db, repo_id)
        record = db.get(DesktopSetting, f"deployment:{repo_id}")
        plan = json.loads(record.value) if record else None
    return deployment.Workspace(root), plan


@router.get("/checkouts/{repo_id}/deployment")
def current_deployment(repo_id: int):
    workspace, plan = deployment_state(repo_id)
    stale = bool(plan and plan["version"] != workspace.version)
    return {**workspace.view(), "plan": None if stale else plan, "stale": stale}


@router.post(
    "/checkouts/{repo_id}/deployment/analyze", dependencies=[Depends(track_agent)]
)
def analyze_deployment(repo_id: int, data: DeploymentScan):
    with deployment.locks[repo_id % len(deployment.locks)]:
        workspace, _ = deployment_state(repo_id)
        workspace.check(data.version)
        with Session() as db:
            prefs = project_preferences.read(db, repo_id)
        connection = model_catalog.read().connection(prefs.profile)
        plan = deployment.analyze(
            workspace, connection, prefs.instructions, data.goal.strip()
        )
        with Session.begin() as db:
            lock_checkout(db, repo_id)
            current = ready_directory(db, repo_id)
            deployment.Workspace(current).check(data.version)
            fresh = project_preferences.read(db, repo_id)
            if fresh != prefs or connection != model_catalog.read().connection(
                fresh.profile
            ):
                raise DesktopError("项目模型或指引已更新，请重新识别。", 409)
            db.merge(
                DesktopSetting(
                    name=f"deployment:{repo_id}",
                    value=json.dumps(plan, ensure_ascii=False),
                )
            )
        return plan


def deployment_choice(repo_id, data):
    workspace, plan = deployment_state(repo_id)
    if not plan or plan["id"] != data.plan_id:
        raise DesktopError(deployment.STALE, 409)
    return workspace, plan


@router.post("/checkouts/{repo_id}/deployment/check")
def check_deployment(repo_id: int, data: DeploymentChoice):
    workspace, plan = deployment_choice(repo_id, data)
    return local_release.review(repo_id, workspace, plan, data.target, data.port)


@router.post("/checkouts/{repo_id}/deployment/start")
def start_deployment(repo_id: int, data: DeploymentStart):
    with deployment.locks[repo_id % len(deployment.locks)]:
        workspace, plan = deployment_choice(repo_id, data)
        values = {k: v.get_secret_value() for k, v in data.values.items()}
        return local_release.start(
            repo_id, workspace, plan, data.target, data.ticket, values, data.port
        )


@router.get("/checkouts/{repo_id}/deployment/status")
def deployment_status(repo_id: int):
    return local_release.status(repo_id)


@router.post("/checkouts/{repo_id}/deployment/{run_id}/stop")
def stop_deployment(repo_id: int, run_id: str):
    return local_release.stop(repo_id, run_id)


class MapAnalysisRequest(BaseModel):
    area: str = Field(default="", max_length=2048)
    version: str = Field(pattern=r"^[0-9a-f]{24}$")
    refresh: bool = False
    review: bool = False
    quick: bool = True


def map_settings(repo_id, version):
    with Session() as db:
        root = ready_directory(db, repo_id)
        prefs = project_preferences.read(db, repo_id)
    connection = model_catalog.read().connection(prefs.profile)
    skill = page_skills.load(f"/local/{repo_id}/map")
    key = map_agent.cache_key(root, version, prefs, connection, skill)
    return root, prefs, connection, skill, key


def map_report_name(repo_id, area):
    return f"map-agent:{repo_id}" + (
        ":" + hashlib.sha256(area.encode()).hexdigest() if area else ""
    )


def stored_map(repo_id, key, area=""):
    with Session() as db:
        row = db.get(DesktopSetting, map_report_name(repo_id, area))
        if row:
            saved = json.loads(row.value)
            if saved["key"] == key:
                saved["report"].setdefault(
                    "revision", hashlib.sha256(row.value.encode()).hexdigest()
                )
                return saved["report"]
    return None


@router.get("/checkouts/{repo_id}/map/agent")
def saved_map_analysis(repo_id: int, version: str, area: str = "", draft: bool = False):
    return read_map_report(repo_id, version, area, draft=draft)


def read_map_report(repo_id, version, area, *, draft=False, index=None):
    """Prefer the edited map. Never regenerate a missing or out-of-date draft."""
    if not draft:
        with Session() as db:
            root = ready_directory(db, repo_id)
            row = db.get(DesktopSetting, map_edits.name(repo_id, root, area))
            saved = json.loads(row.value) if row else None
            if not saved and not db.scalar(
                select(DesktopSetting.name).where(
                    DesktopSetting.name == map_report_name(repo_id, area)
                )
            ):
                return None
        if saved:
            return map_edits.present(saved, index or project_map.build(root))
    *_, key = map_settings(repo_id, version)
    return stored_map(repo_id, key, area)


def task_context(repo_id, root, data=None):
    """Use the saved functional map without triggering model generation."""
    area = data.graph_area if data else ""
    feature = data.graph_feature if data else None
    index = {}
    report = None
    try:
        index = project_map.build(root)
        report = read_map_report(repo_id, index["version"], area, index=index)
    except DesktopError:
        if data and data.graph_version:
            raise
    if feature and (
        not report
        or index.get("version") != data.graph_version
        or report.get("revision") != data.graph_revision
    ):
        raise DesktopError("所选功能或仓库已变化，请刷新项目图谱。", 409)
    node = (
        project_map.focus(index, data.graph_node, data.graph_version)
        if data and data.graph_node
        else None
    )
    return TaskMap(index, report, feature=feature), node


@router.put("/checkouts/{repo_id}/map/agent")
def save_map_edits(repo_id: int, data: map_edits.Edit):
    with map_agent.locks[repo_id % len(map_agent.locks)]:
        with Session.begin() as db:
            root = ready_directory(db, repo_id)
            graph = project_map.build(root)
            if graph["version"] != data.version:
                raise DesktopError("仓库已变化，请刷新工作区再保存。", 409)
            name = map_edits.name(repo_id, root, data.area)
            row = db.get(DesktopSetting, name, with_for_update=True)
            draft = None
            if not row or data.draft_revision is not None:
                draft = saved_map_analysis(repo_id, data.version, data.area, draft=True)
            saved = map_edits.snapshot(
                data, json.loads(row.value) if row else draft, draft
            )
            result = map_edits.present(saved, graph)
            value = json.dumps(saved, ensure_ascii=False)
            if row:
                row.value = value
            else:
                created = db.execute(
                    insert(DesktopSetting)
                    .values(name=name, value=value)
                    .on_conflict_do_nothing()
                )
                if not created.rowcount:
                    raise DesktopError("图谱已更新，请重新打开后再编辑。", 409)
        return result


@router.get("/checkouts/{repo_id}/map/coverage")
def map_coverage(repo_id: int, version: str):
    *_, key = map_settings(repo_id, version)
    name = map_report_name(repo_id, "")
    with Session() as db:
        rows = db.scalars(
            select(DesktopSetting.value).where(
                (DesktopSetting.name == name)
                | DesktopSetting.name.startswith(name + ":")
            )
        )
        files, cited = set(), set()
        for value in rows:
            saved = json.loads(value)
            if saved["key"] != key:
                continue
            report = saved["report"]
            files.update(report["files"])
            cited.update(
                item["path"]
                for item in [
                    report["purpose"],
                    *report["flow"],
                    *report.get("areas", []),
                    *(
                        ref
                        for task in report.get("areas", [])
                        for ref in task.get("members", [])
                    ),
                    *(
                        ref
                        for link in report.get("connections", [])
                        for ref in link.get("evidence", [link])
                    ),
                ]
            )
    return {"files": sorted(files), "cited": sorted(cited)}


@router.post("/checkouts/{repo_id}/map/agent", dependencies=[Depends(track_agent)])
def generate_map_analysis(repo_id: int, data: MapAnalysisRequest):
    root, prefs, connection, skill, key = map_settings(repo_id, data.version)
    agent_progress.note("等待仓库分析任务")
    with map_agent.locks[repo_id % len(map_agent.locks)]:
        agent_progress.note("核对当前仓库的文件索引和源码版本")
        graph = project_map.build(root)
        if data.version != graph["version"]:
            raise DesktopError("仓库已变化，请刷新工作区再生成解读。", 409)
        prior = None
        if data.review or not data.refresh:
            prior = stored_map(repo_id, key, data.area)
            if prior and not data.review:
                return prior
        report = map_agent.analyze(
            root,
            graph,
            prefs,
            connection,
            skill,
            data.area,
            prior=prior,
            quick=data.quick and not data.review,
        )
        report["revision"] = secrets.token_hex(16)
        agent_progress.note("校验引用并保存解读")
        if (
            project_map.build(root)["version"] != data.version
            or map_settings(repo_id, data.version)[-1] != key
        ):
            raise DesktopError("分析期间源码或模型配置发生变化，请重新生成。", 409)
        with Session.begin() as db:
            db.merge(
                DesktopSetting(
                    name=map_report_name(repo_id, data.area),
                    value=json.dumps(
                        {"key": key, "report": report}, ensure_ascii=False
                    ),
                )
            )
        return report


@router.get("/checkouts/{repo_id}/map/source")
def checkout_map_source(
    repo_id: int, path: str, line: int, version: str, evidence: bool = False
):
    with Session() as db:
        root = ready_directory(db, repo_id)
    return project_map.excerpt(
        root, path, line, version, radius=RADIUS if evidence else 4
    )


def project_skill(repo_id: int, data: PageAgentRequest):
    skill = page_skills.load(f"/local/{repo_id}/agent")
    if data.page != skill.path:
        raise DesktopError("项目 Agent 与当前页面不匹配。", 409)
    skill.check(data.version, "project_read", agent="project")
    if data.source_page:
        source = page_skills.load(data.source_page)
        if "handoff_project" not in source.available("workbench") or (
            source.params.get("id") and source.params["id"] != str(repo_id)
        ):
            raise DesktopError("交接任务与目标仓库不匹配。", 409)
        if data.active_file and source.name != "checkout-editor":
            raise DesktopError("交接文件只能来自当前项目编辑器。", 409)
    if data.graph_area or any(
        value is not None
        for value in (
            data.graph_node,
            data.graph_version,
            data.graph_feature,
            data.graph_revision,
        )
    ):
        valid_target = (
            data.graph_feature and data.graph_revision and data.graph_node is None
        ) or (
            data.graph_node
            and data.graph_feature is None
            and data.graph_revision is None
            and not data.graph_area
        )
        if (
            not valid_target
            or not data.graph_version
            or data.origin_chat
            or data.source_page != f"/local/{repo_id}/map"
        ):
            raise DesktopError("请选择当前仓库脉络图中的功能或节点。", 409)
    return skill


@router.post("/checkouts/{repo_id}/agent/retrieve")
def retrieve_sources(repo_id: int, data: PageAgentRequest):
    """Preview the same initial evidence locally, without starting a chat or model."""
    project_skill(repo_id, data)
    if data.origin_chat:
        raise DesktopError("请直接在项目对话中定位源码。", 422)
    with Session() as db:
        root = ready_directory(db, repo_id)
    task_map, graph = task_context(repo_id, root, data)
    active = graph["node"]["path"] if graph else data.active_file
    view = task_map.lookup(data.message, active, initial=True)
    retrieval = Retrieval(root, task_map, project_agent.inventory_paths(root))
    retrieval.retrieve(data.message, view=view, active_file=active)
    return retrieval.report()


@router.post("/checkouts/{repo_id}/agent", dependencies=[Depends(track_agent)])
def project_request(repo_id: int, data: PageAgentRequest):
    skill = project_skill(repo_id, data)
    origin = None
    owner_scope = conversation_scope(None) if data.origin_chat else None
    with Session() as db:
        if data.origin_chat:
            origin = chat_context.handoff_source(
                db, owner_scope, data.origin_chat, data.origin_position, repo_id, data
            )
        root = ready_directory(db, repo_id)
        preferences = project_preferences.read(db, repo_id)
        if data.chat_id:
            chat = chat_context.find(db, f"project:{repo_id}", data.chat_id)
            data.use_memory &= chat.use_memory
            data.suggest_memory &= chat.suggest_memory
    shortcut = project_delivery.shortcut(data.message)
    connection = (
        None if shortcut else model_catalog.read().connection(preferences.profile)
    )

    def execute(history):
        if shortcut:
            skill.check(data.version, "project_review", agent="project")
            if origin:
                shortcut["origin"] = origin
            return shortcut
        task_map, graph = task_context(repo_id, root, data)
        result = project_agent.ask(
            root,
            data.message,
            history,
            skill,
            graph["node"]["path"] if graph else data.active_file,
            data.source_page,
            preferences,
            connection,
            data.use_memory,
            data.suggest_memory,
            task_map=task_map,
            graph_context=graph,
        )
        if origin:
            result["origin"] = origin
        return result

    if data.chat_id:
        return chat_context.run(
            f"project:{repo_id}",
            data,
            execute,
            connection,
            repo_id,
            compact_history=not shortcut,
        )
    return execute([turn.model_dump() for turn in data.history])


@router.post("/checkouts/{repo_id}/agent/apply")
def apply_proposal(repo_id: int, data: ApplyRequest):
    page_skills.load(f"/local/{repo_id}/agent").check(
        data.version, "project_apply", agent="project"
    )
    with Session.begin() as db:
        root = ready_directory(db, repo_id)
        lock_checkout(db, repo_id)
        exchange = None
        if data.chat_id:
            chat_context.find(db, f"project:{repo_id}", data.chat_id)
            exchange = db.get(
                ChatExchange, (data.chat_id, data.position), with_for_update=True
            )
            if (
                not exchange
                or json.loads(exchange.response).get("proposal") != data.proposal
            ):
                raise DesktopError("此修改建议与会话不匹配。", 409)
        prior = (
            {item["path"] for item in local_git.changes(root)} if exchange else set()
        )
        applied = project_agent.apply(root, data.proposal)
        if exchange:
            original = json.loads(exchange.response)
            if original.get("applied"):
                return applied
            clean = {}
            for path in applied["applied"]:
                if path not in prior:
                    try:
                        clean[path] = project_delivery.file_state(root, path)
                    except DesktopError:
                        pass
            original.update(applied=True, applied_files=clean)
            original.setdefault("reports", []).append(
                "已应用补丁到工作区：" + "、".join(applied["applied"])
            )
            if original.get("origin"):
                chat_context.report(
                    db,
                    original["origin"],
                    "项目 Agent 已写入工作区：" + "、".join(applied["applied"]),
                )
            exchange.response = json.dumps(original, ensure_ascii=False)
        return applied


@router.post("/checkouts/{repo_id}/agent/delivery")
def deliver(repo_id: int, data: DeliveryRequest):
    skill = page_skills.load(f"/local/{repo_id}/agent")
    skill.check(data.version, "project_review", agent="project")
    for tool in {
        "review": (),
        "check": ("project_test",),
        "commit": ("project_commit",),
        "push": ("project_push",),
        "commit_push": ("project_commit", "project_push"),
    }[data.action]:
        skill.check(data.version, tool, agent="project")
    with Session.begin() as db:
        if data.action != "review":
            lock_checkout(db, repo_id)
        root = ready_directory(db, repo_id)
        name = fetch_checkout(db, repo_id).full_name
        chat_context.find(db, f"project:{repo_id}", data.chat_id)
        exchange = db.get(
            ChatExchange,
            (data.chat_id, data.position),
            with_for_update=data.action != "review",
        )
        if not exchange or exchange.page != skill.path:
            raise DesktopError("未找到此项目会话中的操作。", 404)
        result = json.loads(exchange.response)
        if result.get("proposal") and not result.get("applied"):
            raise DesktopError("请先应用此补丁，或另开一轮检查现有工作区。", 409)
        if not result.get("applied") and result.get("workflow") not in (
            "test",
            "commit",
            "push",
            "commit_push",
            "review",
        ):
            raise DesktopError("请从项目 Agent 的测试与提交入口开始。", 409)
        prior = result
        if not prior.get("applied"):
            rows = db.scalars(
                select(ChatExchange.response)
                .where(
                    ChatExchange.chat_id == data.chat_id,
                    ChatExchange.position < data.position,
                )
                .order_by(ChatExchange.position.desc())
                .limit(20)
            )
            prior = next(
                (item for item in map(json.loads, rows) if item.get("applied")), {}
            )
        source = prior.get("context", {})
        same_revision = (
            source.get("branch"),
            source.get("commit"),
        ) == project_agent.revision(root)
        suggested = prior.get("applied_files", {}) if same_revision else {}
        outcome = project_delivery.perform(root, name, data, suggested)
        if data.action == "review":
            outcome["message"] = (
                result.get("commit_message") if not result.get("applied") else ""
            ) or (prior.get("commit_message", "") if same_revision else "")
            return outcome
        report = outcome["summary"]
        if outcome.get("warning"):
            report += "。" + outcome["warning"]
        result["reports"] = [*result.get("reports", []), report][-20:]
        exchange.response = json.dumps(result, ensure_ascii=False)
        if result.get("origin"):
            chat_context.report(db, result["origin"], report)
        return outcome


@router.get("/repositories/lookup")
def lookup_repository(address: str):
    name = local_git.github_name(address)
    if not name:
        raise DesktopError("请输入 GitHub 仓库地址或 所有者/仓库名。", 422)
    return github.github_api("repos/" + name, github.PROJECT_FIELDS)


@router.put("/repositories/{repo_id}/readme")
async def retry_readme(repo_id: int, data: ReadmeRequest):
    def write():
        source = github.connection()
        repo = github.github_api(
            f"repositories/{repo_id}",
            "{id,full_name,owner:.owner.login}",
            source=source,
        )
        account = github.github_api("user", "{login}", source=source)
        if (
            repo["id"] != repo_id
            or repo["owner"].casefold() != account["login"].casefold()
        ):
            raise DesktopError("请使用仓库所有者的 GitHub 账号写入 README。", 403)
        github.write_readme(repo, data.content, source)
        return {"saved": True}

    async with auth_actions:
        return await asyncio.to_thread(write)


@router.post("/checkouts/import")
def import_checkout(data: ImportRequest):
    root, name = local_git.import_directory(data.directory)
    with Session.begin() as db:
        # Imported working copies have local IDs, independent of GitHub accounts.
        db.execute(
            insert(GitCheckout)
            .values(
                id=-(secrets.randbits(52) + 1),
                full_name=name,
                directory=str(root),
                visibility="local",
                status="ready",
                message="已导入",
                percent=None,
            )
            .on_conflict_do_nothing(index_elements=["directory"])
        )
        row = db.scalars(
            select(GitCheckout)
            .where(GitCheckout.directory == str(root))
            .with_for_update()
        ).one()
        if row.status == "failed":
            row.status, row.message, row.percent = "ready", "已导入", None
        return checkout_view(row)


@router.get("/settings/tools")
def settings_tools():
    return local_tools.paths()


@router.get("/settings/agents")
def get_agent_settings():
    return model_catalog.read().public()


@router.post("/settings/agents/discover")
def discover_models(data: model_catalog.Draft):
    return agent_model.discover(model_catalog.resolve(data, "catalog-check").runtime())


@router.post("/settings/agents/models")
def import_model(data: model_catalog.ImportModel):
    return model_catalog.import_model(data)


@router.put("/settings/agents/default")
def set_default_model(data: model_catalog.SetDefault):
    return model_catalog.set_default(data)


@router.get("/checkouts/{repo_id}/agent/settings")
def get_project_settings(repo_id: int):
    with Session() as db:
        fetch_checkout(db, repo_id)
        return project_preferences.read(db, repo_id)


@router.put("/checkouts/{repo_id}/agent/settings")
def save_project_settings(repo_id: int, data: project_preferences.ProjectPreferences):
    with Session.begin() as db:
        return project_preferences.save(db, repo_id, data)


@router.put("/settings/clone-root")
def save_clone_root(data: CloneRootRequest):
    root = str(local_git.writable_root(data.root))
    with Session.begin() as db:
        db.execute(
            insert(DesktopSetting)
            .values(name="clone_root", value=root)
            .on_conflict_do_update(index_elements=["name"], set_={"value": root})
        )
    return {"root": root}


@router.post("/directories/browse")
def browse(data: BrowseRequest):
    return local_git.browse_directories(data.directory)


@router.post("/directories/pick")
async def choose_directory(data: BrowseRequest, request: Request):
    return {"directory": await pick_directory(data.directory, request.is_disconnected)}


@router.get("/checkouts")
def checkouts():
    with Session() as db:
        rows = db.scalars(
            select(GitCheckout).order_by(GitCheckout.created_at.desc(), GitCheckout.id)
        )
        return {
            "root": clone_root(db),
            "items": [checkout_view(row) for row in rows],
        }


@router.post("/checkouts", status_code=202)
def enqueue(data: CloneRequest):
    selected = local_git.writable_root(data.root) if data.root is not None else None
    source = github.repository(data.github_id)
    if source.get("id") != data.github_id:
        raise DesktopError("GitHub 返回了不同的仓库，请刷新列表。", 409)
    try:
        with Session.begin() as db:
            root = selected or local_git.writable_root(clone_root(db))
            target = local_git.destination(source["full_name"], root)
            values = dict(
                id=data.github_id,
                full_name=source["full_name"],
                directory=str(target),
                visibility=source["visibility"],
                status="queued",
                message="等待克隆",
                percent=None,
            )
            db.execute(
                insert(GitCheckout)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["id"])
            )
            row = db.get(GitCheckout, data.github_id, with_for_update=True)
            if row.status == "failed" or (
                row.status == "ready" and not os.path.lexists(row.directory)
            ):
                for key, value in values.items():
                    setattr(row, key, value)
            elif data.root is not None and row.directory != str(target):
                raise DesktopError(
                    f"该仓库已有任务或工作副本，保存位置为 {row.directory}。", 409
                )
            return checkout_view(row)
    except IntegrityError:
        raise DesktopError("保存位置已由其他仓库使用，请检查目录。", 409) from None


@router.get("/checkouts/{repo_id}")
def local_details(repo_id: int):
    with Session() as db:
        row = checkout_view(fetch_checkout(db, repo_id))
    result = {"checkout": row, "state": None, "local_error": None, "can_reclone": False}
    if row["status"] == "ready":
        path = Path(row["directory"])
        try:
            result["state"] = local_git.details(path)
        except DesktopError as exc:
            result["local_error"] = str(exc)
            result["can_reclone"] = repo_id > 0 and not os.path.lexists(path)
    return result


@router.get("/checkouts/{repo_id}/changes")
def checkout_changes(repo_id: int):
    with Session() as db:
        path = ready_directory(db, repo_id)
    return local_git.change_summary(path)


@router.get("/checkouts/{repo_id}/diff")
def checkout_diff(repo_id: int, path: str):
    with Session() as db:
        root = ready_directory(db, repo_id)
    return local_git.file_diff(root, path)


@router.post("/checkouts/{repo_id}/branch")
def change_branch(repo_id: int, data: BranchRequest):
    with Session.begin() as db:
        path = ready_directory(db, repo_id)
        lock_checkout(db, repo_id)
        return {"branch": local_git.switch_branch(path, data.ref, data.expected)}


@router.post("/checkouts/{repo_id}/pull")
def pull(repo_id: int):
    with Session.begin() as db:
        row = fetch_checkout(db, repo_id)
        if row.status != "ready":
            raise DesktopError("请等克隆完成后再拉取。", 409)
        lock_checkout(db, row.id)
        return {"message": local_git.pull(Path(row.directory), row.full_name)}


@router.post("/checkouts/{repo_id}/open")
def open_checkout(repo_id: int):
    with Session() as db:
        row = fetch_checkout(db, repo_id)
        if row.status != "ready":
            raise DesktopError("请等克隆完成后再打开目录。", 409)
        directory = Path(row.directory)
    local_git.verify_checkout(directory)
    if sys.platform == "win32":
        try:
            os.startfile(directory)
        except OSError:
            raise DesktopError("无法打开资源管理器，请检查仓库目录。", 503) from None
        return {"opened": True}
    opener = shutil.which("open" if sys.platform == "darwin" else "xdg-open")
    if not opener:
        raise DesktopError("系统文件管理器不可用，请复制页面上的本地路径。", 503)
    try:
        subprocess.run(
            [opener, str(directory)], check=True, capture_output=True, timeout=10
        )
    except (subprocess.SubprocessError, OSError):
        raise DesktopError(
            "无法打开文件管理器，请复制本地路径后手动打开。", 503
        ) from None
    return {"opened": True}


@router.post("/checkouts/{repo_id}/editor")
def open_editor(
    repo_id: int, request: Request, response: Response, file: str | None = None
):
    with Session() as db:
        row = fetch_checkout(db, repo_id)
        if row.status != "ready":
            raise DesktopError("请等克隆完成后再打开编辑器。", 409)
        directory, name = Path(row.directory), row.full_name
    local_git.verify_checkout(directory)
    selected = None
    if file is not None:
        path = directory / local_git.checkout_file(file)
        if path.resolve().is_relative_to(directory) and path.is_file():
            selected = path
    origin = request.headers.get("origin")
    authority = request.headers.get("x-forwarded-host") or request.headers["host"]
    host = urlsplit(origin or ("http://" + authority)).hostname
    if host not in {"localhost", "127.0.0.1"}:
        raise DesktopError("请通过 http://localhost:3100 打开本地编辑器。", 403)
    if sys.platform == "win32":
        path = (selected or directory).resolve()
        return {
            "full_name": name,
            "desktop": True,
            "url": "vscode://file/" + quote(path.as_posix(), safe="/:"),
        }
    connection = editor.open()
    response.set_cookie(
        "devdock_editor",
        connection.token,
        path=connection.prefix,
        httponly=True,
        samesite="strict",
    )
    return {
        "url": connection.workspace_url(host, directory, selected),
        "full_name": name,
    }
