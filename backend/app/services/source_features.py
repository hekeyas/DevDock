"""Combine optional language facts and generic source clues into one navigable map."""

from collections import defaultdict
from pathlib import PurePosixPath
import re

from app.services import source_index


def readable(value):
    value = re.sub(r"([a-z0-9])([A-Z])|([A-Z])(?=[A-Z][a-z])", r"\1\3 \2", value)
    return " ".join(re.findall(r"[^\W_]+", value)) or value


def task(path, facts, role, source):
    info = facts.get("capability", {})
    actions = []
    documented = []
    notes, anchors = ([], []) if info else source_index.hints(source)
    for method in info.get("methods", []):
        if role == "API 接口" and not method["routes"]:
            continue
        if method["doc"]:
            documented.append(method["doc"])
        label = method["doc"] or (
            "启动应用" if method["entry"] else readable(method["name"])
        )
        for route in method["routes"] or [None]:
            action = dict(
                label=label, path=path, line=route["line"] if route else method["line"]
            )
            if route:
                action["endpoint"] = route["verb"] + " " + route["path"]
            actions.append(action)
    if not info:
        for route in facts.get("routes", []):
            actions.append(
                dict(
                    label=readable(route["parent"]),
                    line=route["line"],
                    path=path,
                    endpoint=route["verb"] + " " + route["path"],
                )
            )
        actions.extend(dict(label=label, path=path, line=line) for line, label in notes)
    heading = info.get("heading") or readable(PurePosixPath(path).stem)
    description = info.get("description", "")
    if (
        description
        and len(description) <= 25
        and not re.search("[，,；。]", description)
    ):
        heading, description = description, ""
    if description and not description.endswith(("。", "！", "？", ".")):
        description += "。"
    if not description and documented:
        description = "。".join(dict.fromkeys(documented[:3])) + "。"
    elif not description and notes:
        description = notes[0][1]
    elif not description and role == "API 接口" and actions:
        description = f"提供 {len(actions)} 个接口，可展开查看请求方式和源码位置。"
    elif not description and actions:
        description = f"包含 {len(actions)} 项公开操作。"
    return dict(
        id=path,
        path=path,
        line=info.get("line") or (notes[0][0] if notes else next(iter(anchors), 1)),
        title=heading,
        text=description,
        role=role,
        actions=actions,
        anchors=anchors,
    )


def extend(graph, facts, sources, generic):
    """Preserve visible UI tasks. Only draw edges with actual source evidence."""
    features = graph["source_clues"]
    present = {item["path"] for item in features["items"]}
    overview = graph["overview"]
    owners = {p: g for g in overview["modules"] for p in g["files"]}
    has_routes = any(f.get("routes") for f in facts.values())
    structured = has_routes or any(f.get("capability") for f in facts.values())
    candidates = {}
    groups = defaultdict(list)
    for path, f in facts.items():
        category = owners[path]["category"]
        if (
            path in present
            or f.get("test")
            or category == "测试"
            or source_index.priority(path) == 2
        ):
            continue
        if f.get("routes"):
            role = "API 接口"
        elif f.get("capability"):
            if has_routes and category not in {"业务服务", "外部服务"}:
                continue
            role = (
                category
                if category in {"外部服务", "业务服务", "应用入口"}
                else "公开能力"
            )
        elif path in generic or not (structured or present):
            role = "模块线索"
        else:
            continue
        candidates[path] = task(path, f, role, sources[path])
    if not candidates:
        return

    # Shared imports are never evidence of a workflow. Keep the reference kind visible.
    paths = {n["id"]: n["path"] for n in graph["nodes"]}
    links = {}
    operations = {
        path + "#" + method["symbol"]: method["doc"]
        for path, f in facts.items()
        for method in f.get("capability", {}).get("methods", [])
        if method["doc"] and method["routes"]
    }
    supported = defaultdict(list)
    for edge in graph["edges"]:
        kind = edge["kind"]
        if kind not in {"调用", "HTTP 请求", "引用", "导入", "使用组件"}:
            continue
        a, b = (paths[edge[k]] for k in ("source", "target"))
        if a == b or b not in candidates or (a not in candidates and a not in present):
            continue
        if kind in {"导入", "引用", "使用组件"} and candidates[b]["role"] != "模块线索":
            continue
        label = ("请求匹配" if kind == "HTTP 请求" else kind) + (
            " · 静态推断" if edge["inferred"] else ""
        )
        link = links.setdefault(
            (a, b), dict(source=a, target=b, label=label, evidence=[])
        )
        if kind == "调用" and (doc := operations.get(edge["source"])):
            supported[a, b].append(doc)
        ref = dict(path=edge["path"], line=edge["line"])
        if ref not in link["evidence"]:
            link["evidence"].append(ref)

    for key, docs in supported.items():
        links[key]["description"] = (
            "相关操作包括" + "、".join(list(dict.fromkeys(docs))[:2]) + "。"
        )
    visible = {
        p for p, item in candidates.items() if item["role"] in {"API 接口", "模块线索"}
    }
    if has_routes:
        while True:
            more = {b for a, b in links if a in visible or a in present} - visible
            if not more:
                break
            visible.update(more)
    else:
        visible = set(candidates)
    features["links"].extend(
        e for (a, b), e in links.items() if a in visible or a in present
    )
    for path, item in candidates.items():
        if path in visible:
            group = (
                owners[path]["label"] if item["role"] == "模块线索" else item["role"]
            )
            groups[group].append(item)
    order = ["API 接口", "应用入口", "业务服务", "外部服务", "公开能力"]
    for heading in sorted(
        groups, key=lambda key: order.index(key) if key in order else len(order)
    ):
        items = groups[heading]
        items.sort(
            key=lambda item: (
                item["path"] not in overview["entries"],
                -sum(
                    bool(m["doc"])
                    for m in facts[item["path"]]
                    .get("capability", {})
                    .get("methods", [])
                    if m["routes"]
                ),
                not item["text"],
                item["path"],
            )
        )
        features["groups"].append(
            dict(title=heading, heading=heading, items=[item["id"] for item in items])
        )
        features["items"].extend(items)
    features["summary"] = dict(
        title=overview["project_type"],
        text=overview["description"],
        routes=sum(len(f.get("routes", [])) for f in facts.values()),
        files=len(sources),
        mixed=bool(present),
    )
