"""User-owned functional maps. Source citations can only come from the saved base."""

import hashlib
import secrets
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.services import architecture
from app.services.errors import DesktopError

Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
TaskId = Annotated[
    str, StringConstraints(pattern=r"^(ai:[0-9]+|user:[a-zA-Z0-9-]{1,64})$")
]


class Summary(BaseModel):
    title: Title
    text: Text = ""


class Task(Summary):
    id: TaskId
    group: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class Link(BaseModel):
    source: TaskId
    target: TaskId
    label: Title
    description: Text = ""
    original: int | None = Field(default=None, ge=0)


class Edit(BaseModel):
    area: str = Field(default="", max_length=2048)
    version: str = Field(pattern=r"^[0-9a-f]{24}$")
    revision: str
    draft_revision: str | None = None
    purpose: Summary
    areas: list[Task] = Field(min_length=1)
    connections: list[Link]
    flow: list[TaskId]


def name(repo_id, root, area):
    scope = hashlib.sha256(f"{root}\0{area}".encode()).hexdigest()
    return f"map-user:{repo_id}:{scope}"


def snapshot(edit: Edit, active, draft=None):
    if not active or active["revision"] != edit.revision:
        raise DesktopError("图谱已更新，请重新打开后再编辑。", 409)
    base = active
    if edit.draft_revision is not None:
        if not draft or draft["revision"] != edit.draft_revision:
            raise DesktopError("模型草稿已更新，请重新查看草稿。", 409)
        base = draft
    old = {a["id"]: a for a in base["areas"]}
    areas = {}
    titles = set()
    for item in edit.areas:
        if item.id in areas or item.title in titles:
            raise DesktopError("功能编号和名称不能重复。")
        if item.id not in old and not item.id.startswith("user:"):
            raise DesktopError("找不到原功能，请重新打开图谱。")
        titles.add(item.title)
        task = dict(files=[], members=[])
        task.update(old.get(item.id, {}))
        task.update(item.model_dump(), label=item.title)
        areas[item.id] = task

    links = []
    used = set()
    for link in edit.connections:
        if (
            link.source not in areas
            or link.target not in areas
            or link.source == link.target
        ):
            raise DesktopError("关联的来源和目标必须是两个不同的现有功能。")
        row = dict(evidence=[], type="手动关联")
        if link.original is not None:
            if link.original in used or link.original >= len(base["connections"]):
                raise DesktopError("原关联不存在或被重复使用。")
            used.add(link.original)
            previous = base["connections"][link.original]
            if (previous["source"], previous["target"]) == (link.source, link.target):
                row.update(previous)
        row.update(link.model_dump(exclude={"original"}))
        links.append(row)
    if any(i not in areas for i in edit.flow):
        raise DesktopError("主要流程中存在已移除的功能。")
    return dict(
        manual=True,
        version=base["version"],
        revision=secrets.token_hex(16),
        purpose={**base["purpose"], **edit.purpose.model_dump()},
        areas=list(areas.values()),
        connections=links,
        flow=[{"id": i} for i in edit.flow],
    )


def present(saved, graph):
    # Never attach an old line number to changed source, even when a path still exists.
    stale = saved["version"] != graph["version"]

    def visible(item):
        if not stale:
            return item
        return {k: v for k, v in item.items() if k not in ("path", "line")}

    tasks = {
        t["id"]: (dict(visible(t), files=[], members=[]) if stale else t)
        for t in saved["areas"]
    }
    links = [
        dict(visible(e), evidence=[]) if stale else e for e in saved["connections"]
    ]
    projection = architecture.build(graph, tasks.values(), links, manual=True)
    projection.pop("flows")
    return dict(
        saved,
        stale=stale,
        purpose=visible(saved["purpose"]),
        areas=list(tasks.values()),
        connections=links,
        flow=[tasks[step["id"]] for step in saved["flow"]],
        architecture=projection,
    )
