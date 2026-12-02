"""Local encrypted model catalog and server-owned provider routes."""

import json
import os
import re
import secrets
from pathlib import Path
from tempfile import mkstemp

from cryptography.fernet import Fernet, InvalidToken
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    model_validator,
)

from app.services import agent_settings
from app.services.github import DesktopError

# Matches DeerFlow's managed-model provider registry.
PROVIDERS = {
    "openai": ("OpenAI", "https://api.openai.com/v1"),
    "anthropic": ("Anthropic", "https://api.anthropic.com"),
    "deepseek": ("DeepSeek", "https://api.deepseek.com"),
    "qwen-cn": (
        "阿里云百炼 · 通义千问",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    ),
    "doubao": ("火山方舟 · 北京", "https://ark.cn-beijing.volces.com/api/v3"),
    "doubao-coding": (
        "火山方舟 · Coding Plan",
        "https://ark.cn-beijing.volces.com/api/coding/v3",
    ),
    "byteplus-agent-plan": (
        "BytePlus · Agent Plan",
        "https://ark.ap-southeast.bytepluses.com/api/plan/v3",
    ),
    "moonshot-cn": ("月之暗面 · Kimi", "https://api.moonshot.cn/v1"),
    "zhipu-cn": ("智谱开放平台", "https://open.bigmodel.cn/api/paas/v4"),
    "zai": ("Z.AI · 国际", "https://api.z.ai/api/paas/v4"),
    "minimax": ("MiniMax · 国际", "https://api.minimax.io/v1"),
    "minimax-cn": ("MiniMax · 国内", "https://api.minimaxi.com/v1"),
    "stepfun": ("阶跃星辰", "https://api.stepfun.com/v1"),
    "openai-compatible": ("自定义 OpenAI 兼容服务", ""),
}
CUSTOM = "openai-compatible"
MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/@+\-]{0,179}")


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: str
    base_url: str = Field(default="", max_length=2048)
    api_key: SecretStr | None = Field(default=None, max_length=4096)
    source: str = Field(default="", max_length=64)
    revision: str = Field(default="", max_length=64)

    @model_validator(mode="after")
    def validate_route(self):
        if self.provider not in PROVIDERS:
            raise ValueError("未知供应商")
        if self.provider == CUSTOM:
            if not self.base_url:
                raise ValueError("需要服务地址")
            self.base_url = agent_settings.Preferences.endpoint(self.base_url)
        elif self.base_url:
            raise ValueError("预设供应商的地址由服务端指定")
        if self.api_key:
            key = self.api_key.get_secret_value()
            if any(not 33 <= ord(ch) <= 126 for ch in key):
                raise ValueError("无效密钥")
        return self


class ImportModel(Draft):
    model: str = Field(pattern=MODEL_ID.pattern.join(("^", "$")))


class SetDefault(BaseModel):
    profile: str = Field(max_length=64)
    revision: str = Field(max_length=64)


class Profile(BaseModel):
    id: str
    provider: str
    base_url: str
    model: str
    api_key: SecretStr | None = None
    effort: agent_settings.Effort | None = None

    def runtime(self):
        return agent_settings.Connection(
            provider="api",
            base_url=self.base_url,
            model=self.model,
            api_key=self.api_key,
            effort=self.effort,
            vendor=self.provider,
        )


class Catalog(BaseModel):
    revision: str = ""
    default: str = "codex"
    profiles: list[Profile] = Field(default_factory=list)
    cli_model: str = ""
    cli_effort: agent_settings.Effort | None = None

    def profile(self, ref):
        for profile in self.profiles:
            if profile.id == ref:
                return profile
        raise DesktopError("此模型已不可用，请重新选择。", 409)

    def connection(self, ref=""):
        ref = ref or self.default
        if ref == "codex":
            return agent_settings.Connection(
                model=self.cli_model, effort=self.cli_effort
            )
        return self.profile(ref).runtime()

    def public(self):
        return {
            "revision": self.revision,
            "default": self.default,
            "providers": [{"id": k, "label": v[0]} for k, v in PROVIDERS.items()],
            "models": [
                {
                    "id": p.id,
                    "provider": p.provider,
                    "model": p.model,
                    "base_url": p.base_url if p.provider == CUSTOM else "",
                    "has_api_key": bool(p.api_key),
                }
                for p in self.profiles
            ],
        }


def paths():
    original = agent_settings.filename()
    return original.with_suffix(".enc"), original.with_suffix(".key")


def read():
    path, key = paths()
    try:
        encrypted = path.read_bytes()
    except FileNotFoundError:
        # Existing installations retain their working transport, not global role prompts.
        previous = agent_settings.load_legacy()
        if previous.provider == "codex":
            return Catalog(cli_model=previous.model, cli_effort=previous.effort)
        profile = Profile(
            id="legacy",
            provider=CUSTOM,
            model=previous.model,
            effort=previous.effort,
            api_key=previous.api_key,
            base_url=previous.base_url,
        )
        return Catalog(default=profile.id, profiles=[profile])
    try:
        return Catalog.model_validate_json(Fernet(key.read_bytes()).decrypt(encrypted))
    except (OSError, ValueError, InvalidToken, ValidationError):
        raise DesktopError(
            "无法读取本机模型库，请检查配置文件和本机密钥。", 503
        ) from None


def write_private(path: Path, data: bytes):
    fd, name = mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def change(expected, mutate):
    path, key = paths()
    try:
        with agent_settings._locked_file(path):
            catalog = read()
            if expected != catalog.revision:
                raise DesktopError("模型配置已更新，请刷新后重试。", 409)
            mutate(catalog)
            catalog.revision = secrets.token_hex(12)
            if not key.exists():
                write_private(key, Fernet.generate_key())
            data = catalog.model_dump()
            for entry, profile in zip(data["profiles"], catalog.profiles):
                entry["api_key"] = (
                    profile.api_key.get_secret_value() if profile.api_key else None
                )
            write_private(
                path, Fernet(key.read_bytes()).encrypt(json.dumps(data).encode())
            )
            return catalog.public()
    except OSError:
        raise DesktopError("无法保存本机模型库。", 503) from None


def resolve(draft: Draft, model: str):
    catalog = read()
    if catalog.revision != draft.revision:
        raise DesktopError("模型配置已更新，请刷新后重试。", 409)
    url = PROVIDERS[draft.provider][1] or draft.base_url
    key = draft.api_key
    if key is None and draft.source:
        source = catalog.profile(draft.source)
        if (source.provider, source.base_url) != (draft.provider, url):
            raise DesktopError("请重新输入此供应商的 API Key。", 422)
        key = source.api_key
    if draft.provider != CUSTOM and not (key and key.get_secret_value()):
        raise DesktopError("请输入供应商的 API Key。", 422)
    return Profile(
        id=secrets.token_hex(12),
        provider=draft.provider,
        base_url=url,
        model=model,
        api_key=key,
    )


def import_model(draft: ImportModel):
    from app.services.agent_model import structured

    profile = resolve(draft, draft.model)
    structured(
        '这是连接测试，请返回 {"status":"ok"}。',
        {"status": {"type": "string", "enum": ["ok"]}},
        role="default",
        connection=profile.runtime(),
    )

    def upsert(catalog):
        for existing in catalog.profiles:
            if (existing.provider, existing.base_url, existing.model) == (
                profile.provider,
                profile.base_url,
                profile.model,
            ):
                existing.api_key = profile.api_key
                catalog.default = existing.id
                break
        else:
            catalog.profiles.append(profile)
            catalog.default = profile.id

    return change(draft.revision, upsert)


def set_default(update: SetDefault):
    def select(catalog):
        catalog.connection(update.profile)
        catalog.default = update.profile

    return change(update.revision, select)
