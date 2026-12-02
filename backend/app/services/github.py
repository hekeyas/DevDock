"""GitHub access for the signed-in user of this workstation."""

import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.services.errors import DesktopError
from app.db.models import DesktopSetting
from app.db.session import Session

DEVICE_URL = "https://github.com/login/device"
PROJECT_KEYS = (
    "id",
    "full_name",
    "description",
    "visibility",
    "language",
    "default_branch",
    "pushed_at",
)
PROJECT_FIELDS = "{" + ",".join(PROJECT_KEYS) + "}"
CREATE_UNCONFIRMED = "暂时无法确认仓库是否已创建，请先刷新 GitHub 仓库列表。"
REPOS_ENDPOINT = "user/repos?visibility=all&affiliation=owner,collaborator,organization_member&sort=pushed&direction=desc&per_page=100"
DEVICE_CONFIG = Path(__file__).resolve().parents[3] / ".local" / "github"
Connection = Literal["system", "device", "disconnected"]


def connection() -> str:
    with Session() as db:
        setting = db.get(DesktopSetting, "github_connection")
        return setting.value if setting else "system"


def set_connection(source: Connection):
    try:
        with Session.begin() as db:
            db.execute(
                insert(DesktopSetting)
                .values(name="github_connection", value=source)
                .on_conflict_do_update(index_elements=["name"], set_={"value": source})
            )
    except SQLAlchemyError as exc:
        raise DesktopError("无法保存 GitHub 登录状态，请重试。", 503) from exc


def gh_env(source: str = "system") -> dict[str, str]:
    env = {
        **os.environ,
        "GH_HOST": "github.com",
        "GH_NO_UPDATE_NOTIFIER": "1",
        "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1",
        "NO_COLOR": "1",
    }
    if source == "device":
        env["GH_CONFIG_DIR"] = str(DEVICE_CONFIG)
        env.pop("GH_TOKEN", None)
        env.pop("GITHUB_TOKEN", None)
    return env


def network_env(source: str | None = None) -> dict[str, str]:
    source = source if source is not None else connection()
    if source not in {"system", "device"}:
        raise DesktopError("请先在 DevDock 登录 GitHub。", 401)
    return gh_env(source)


def gh_executable() -> str:
    binary = shutil.which("gh")
    if not binary:
        raise DesktopError("请先在这台电脑安装 GitHub CLI（gh），然后重试。", 503)
    return binary


def valid_repo_part(name: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name)) and name.lower() not in {
        ".",
        "..",
        ".git",
    }


def github_api(
    endpoint: str,
    fields: str | None = None,
    *,
    paginate: bool = False,
    source: str | None = None,
    payload: dict | None = None,
    method: Literal["POST", "PUT"] = "POST",
):
    env = network_env(source)
    args = [gh_executable(), "api", "--hostname", "github.com"]
    if payload is not None:
        args.extend(["--method", method, "--input", "-"])
    if paginate:
        args.append("--paginate")
        # One compact JSON object per result, across every page.
        fields = f".[] | {fields} | @json"
    args.append(endpoint)
    if fields:
        args.extend(["--jq", fields])
    try:
        result = subprocess.run(
            args,
            stdin=subprocess.DEVNULL if payload is None else None,
            input=json.dumps(payload, ensure_ascii=False)
            if payload is not None
            else None,
            capture_output=True,
            text=True,
            env=env,
            timeout=90 if paginate else 20,
        )
    except subprocess.TimeoutExpired:
        if method == "PUT":
            raise DesktopError("GitHub 写入 README 超时。", 504) from None
        raise DesktopError(
            CREATE_UNCONFIRMED
            if payload is not None
            else "GitHub 响应超时，请稍后重试。",
            504,
        ) from None
    if result.returncode:
        detail = result.stderr.lower()
        if any(
            s in detail
            for s in ("http 401", "gh auth login", "not logged", "bad credentials")
        ):
            raise DesktopError("请登录 GitHub 后重试。", 401)
        if method == "PUT":
            raise DesktopError(
                "GitHub 未确认 README 写入，请检查文件是否已存在以及仓库写入权限。", 409
            )
        if payload is not None:
            detail += " " + result.stdout.lower()
            if "http 422" in detail:
                if "already exists" in detail or "already_exists" in detail:
                    raise DesktopError("此账号下已有同名仓库，请换一个名称。", 409)
                raise DesktopError("GitHub 未接受这些仓库设置，请检查名称和描述。", 422)
            if "http 429" in detail or "rate limit" in detail:
                raise DesktopError("请求过于频繁，请稍后再创建仓库。", 429)
            if "http 403" in detail:
                raise DesktopError(
                    "当前 GitHub 授权无法创建仓库，请检查账号的仓库写入权限。", 403
                )
            raise DesktopError(CREATE_UNCONFIRMED, 502)
        if "http 404" in detail:
            raise DesktopError("仓库已移除，或当前 GitHub 账号没有访问权限。", 404)
        if "http 403" in detail or "http 429" in detail:
            raise DesktopError(
                "GitHub 暂时限制了此请求，请检查账号的组织授权或稍后重试。", 403
            )
        raise DesktopError("暂时无法连接 GitHub，请检查网络后重试。", 502)
    if paginate:
        return [json.loads(line) for line in result.stdout.split("\n") if line]
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        if method == "PUT":
            raise DesktopError("GitHub 未确认 README 写入。", 502) from None
        raise DesktopError(
            CREATE_UNCONFIRMED
            if payload is not None
            else "GitHub 返回了无效的数据，请重试。",
            502,
        ) from None


def account() -> dict:
    source = connection()
    if source == "disconnected":
        return {"login": None, "disconnected": True}
    try:
        return github_api("user", "{login}", source=source)
    except DesktopError as exc:
        if exc.status == 401:
            return {"login": None}
        raise


def connect_system_account() -> dict:
    account = github_api("user", "{login}", source="system")
    set_connection("system")
    return account


def repositories() -> list:
    return github_api(REPOS_ENDPOINT, PROJECT_FIELDS, paginate=True)


def create_repository(
    *,
    owner: str,
    name: str,
    description: str,
    visibility: Literal["private", "public"],
    auto_init: bool,
    readme: str | None = None,
) -> dict:
    name = name.strip()
    if not valid_repo_part(name):
        raise DesktopError(
            "请输入有效的仓库名称，可使用 1 至 100 个英文字母、数字、连字符、下划线或点。",
            422,
        )
    source = connection()
    account = github_api("user", "{login}", source=source)
    if account["login"].casefold() != owner.casefold():
        raise DesktopError("当前 GitHub 账号已变更，请刷新页面后再创建仓库。", 409)
    repo = github_api(
        "user/repos",
        source=source,
        payload={
            "name": name,
            "description": description.strip(),
            "private": visibility == "private",
            "auto_init": auto_init if readme is None else False,
        },
    )
    if not isinstance(repo, dict) or not all(key in repo for key in PROJECT_KEYS):
        raise DesktopError(CREATE_UNCONFIRMED, 502)
    created = {key: repo[key] for key in PROJECT_KEYS}
    if readme is not None:
        try:
            write_readme(created, readme, source)
        except DesktopError as exc:
            created["readme_error"] = str(exc)
    return created


def write_readme(repo: dict, content: str, source: str):
    encoded = base64.b64encode(content.encode()).decode("ascii")
    # Omit sha so GitHub cannot replace an existing file, including during a retry.
    endpoint = f"repos/{repo['full_name']}/contents/README.md"
    try:
        github_api(
            endpoint,
            source=source,
            method="PUT",
            payload={"message": "Add README.md", "content": encoded},
        )
    except DesktopError as error:
        try:
            existing = github_api(endpoint, "{content,encoding}", source=source)
            if (
                existing.get("encoding") == "base64"
                and "".join((existing.get("content") or "").split()) == encoded
            ):
                return
        except DesktopError:
            pass
        raise error


def repository(repo_id: int) -> dict:
    return github_api(f"repositories/{repo_id}", PROJECT_FIELDS)


class DeviceLogin:
    def __init__(self, on_authorized: Callable[[], None] | None = None):
        self.on_authorized = on_authorized
        self.task: asyncio.Task | None = None
        self.phase = "idle"
        self.code: str | None = None
        self.message: str | None = None

    def snapshot(self) -> dict:
        return {
            "phase": self.phase,
            "code": self.code,
            "url": DEVICE_URL,
            "message": self.message,
        }

    def start(self) -> dict:
        if self.task is None or self.task.done():
            binary = gh_executable()
            self.phase, self.code, self.message = "waiting", None, None
            self.task = asyncio.create_task(self._run(binary))
        return self.snapshot()

    async def cancel(self):
        if self.task is not None and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.phase, self.code, self.message = "idle", None, None

    async def _run(self, binary: str):
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                binary,
                "auth",
                "login",
                "--hostname",
                "github.com",
                "--git-protocol",
                "https",
                "--web",
                env={**gh_env("device"), "GH_BROWSER": "true"},
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            async with asyncio.timeout(900):
                async for line in process.stdout:
                    match = re.search(
                        rb"one-time code:\s*([A-Z0-9]{4}-[A-Z0-9]{4})", line, re.I
                    )
                    if match:
                        self.code = match.group(1).decode("ascii").upper()
                if await process.wait() != 0:
                    raise DesktopError("GitHub 授权未完成，请重新登录。")
            if self.on_authorized:
                self.on_authorized()
            self.phase = "complete"
        except TimeoutError:
            self.phase, self.message = "failed", "授权码已过期，请重新登录。"
        except (OSError, DesktopError):
            self.phase, self.message = (
                "failed",
                "未能完成 GitHub 授权，请检查网络后重试。",
            )
        finally:
            self.code = None
            if process is not None and process.returncode is None:
                process.kill()
                await process.wait()
