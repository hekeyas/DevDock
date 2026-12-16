"""Local model connection and per-agent preferences."""

import os
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)

from app.services.errors import DesktopError

PROJECT = Path(__file__).resolve().parents[3]

Scope = Literal["default", "workbench", "project"]
Effort = Literal["low", "medium", "high"]
_write_lock = Lock()


class RoleOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    model: str = Field(
        default="", max_length=180, pattern=r"^([a-zA-Z0-9][a-zA-Z0-9._:/@+\-]*)?$"
    )
    effort: Effort | None = None


class AgentOptions(RoleOptions):
    instructions: str = Field(default="", max_length=4000)


class Preferences(RoleOptions):
    provider: Literal["codex", "api"] = "codex"
    base_url: str = Field(default="", max_length=2048)
    workbench: AgentOptions = Field(default_factory=AgentOptions)
    project: AgentOptions = Field(default_factory=AgentOptions)

    @field_validator("base_url")
    @classmethod
    def endpoint(cls, value: str) -> str:
        if not value:
            return ""
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
            or any(c.isspace() for c in value)
        ):
            raise ValueError("请输入不含凭据、查询参数或片段的 HTTP(S) API 地址。")
        _ = url.port
        return value.rstrip("/")

    @model_validator(mode="after")
    def api_requires_model(self):
        if self.provider == "api" and (not self.base_url or not self.model):
            raise ValueError("API 连接需要服务地址和默认模型。")
        return self

    def options(self, role: Scope) -> AgentOptions:
        if role != "project":
            return AgentOptions(model=self.model, effort=self.effort)
        override = self.project
        return AgentOptions(
            model=override.model or self.model,
            effort=override.effort or self.effort,
            instructions=override.instructions,
        )


class Connection(Preferences):
    vendor: str = ""
    revision: str = Field(default="", max_length=64)
    api_key: SecretStr | None = None

    def public(self) -> dict:
        return {
            **self.model_dump(exclude={"api_key"}),
            "has_api_key": bool(self.api_key and self.api_key.get_secret_value()),
        }


def filename() -> Path:
    return Path(
        os.environ.get("DEVDOCK_AGENT_SETTINGS_FILE")
        or PROJECT / ".local/agent-settings.json"
    )


def load_legacy() -> Connection:
    try:
        return Connection.model_validate_json(filename().read_bytes())
    except FileNotFoundError:
        return Connection()
    except (OSError, ValidationError):
        raise DesktopError("无法读取本机 Agent 配置。", 503) from None


@contextmanager
def _locked_file(path: Path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (
        _write_lock,
        os.fdopen(
            os.open(str(path) + ".lock", os.O_CREAT | os.O_RDWR, 0o600), "r+b"
        ) as guard,
    ):
        if os.name == "posix":
            import fcntl

            fcntl.flock(guard.fileno(), fcntl.LOCK_EX)
        elif os.name == "nt":
            import msvcrt

            msvcrt.locking(guard.fileno(), msvcrt.LK_LOCK, 1)
        yield


def load() -> Connection:
    from app.services.model_catalog import read

    return read().connection()
