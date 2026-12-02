from datetime import datetime, timezone
from uuid import uuid4
import re

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.db.models import DesktopSetting, GitCheckout
from app.services import model_catalog
from app.services.github import DesktopError


class Memory(BaseModel):
    id: str = Field(max_length=64)
    text: str = Field(min_length=1, max_length=1200)
    source: str = Field(default="", max_length=64)
    updated: str = Field(default="", max_length=50)


class ProjectPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    profile: str = Field(default="", max_length=64)
    instructions: str = Field(default="", max_length=4000)
    memories: list[Memory] = Field(default_factory=list, max_length=160)
    use_memories: bool = True
    suggest_memories: bool = True
    revision: int = Field(default=0, ge=0)


def read(db, repo_id):
    row = db.get(DesktopSetting, f"project-agent:{repo_id}")
    return (
        ProjectPreferences.model_validate_json(row.value)
        if row
        else ProjectPreferences()
    )


def save(db, repo_id, update):
    checkout = db.scalar(
        select(GitCheckout).where(GitCheckout.id == repo_id).with_for_update()
    )
    if not checkout:
        raise DesktopError("本机还没有这个仓库。", 404)
    model_catalog.read().connection(update.profile)
    previous = read(db, repo_id)
    if previous.revision != update.revision:
        raise DesktopError("项目配置已更新，请刷新后重试。", 409)
    existing = {m.id: m for m in previous.memories}
    if len({m.id for m in update.memories}) != len(update.memories):
        raise DesktopError("记忆条目重复。", 422)
    for item in update.memories:
        old = existing.get(item.id)
        item.source = old.source if old else ""
        item.updated = (
            old.updated
            if old and old.text == item.text
            else datetime.now(timezone.utc).isoformat()
        )
    saved = update.model_copy(update={"revision": previous.revision + 1})
    db.merge(
        DesktopSetting(name=f"project-agent:{repo_id}", value=saved.model_dump_json())
    )
    return saved


def remember(db, repo_id, text, chat_id):
    db.scalar(select(GitCheckout).where(GitCheckout.id == repo_id).with_for_update())
    prefs = read(db, repo_id)
    if any(item.text == text for item in prefs.memories):
        return
    if len(prefs.memories) >= 160:
        raise DesktopError("项目记忆已满，请先整理已有条目。", 409)
    prefs.memories.append(
        Memory(
            id=uuid4().hex,
            text=text,
            source=chat_id,
            updated=datetime.now(timezone.utc).isoformat(),
        )
    )
    prefs.revision += 1
    db.merge(
        DesktopSetting(name=f"project-agent:{repo_id}", value=prefs.model_dump_json())
    )


def relevant(memories, query):
    def terms(value):
        words = set(re.findall(r"[a-z0-9_.-]+", value.casefold()))
        for run in re.findall(r"[一-鿿]+", value):
            words.update(run[i : i + 2] for i in range(max(1, len(run) - 1)))
        return words

    query_terms = terms(query)
    ranked = sorted(
        memories,
        key=lambda m: (len(query_terms & terms(m.text)), m.updated),
        reverse=True,
    )
    return ranked[:6]
