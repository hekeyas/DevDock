"""Project source facts onto functional nodes without discarding internal links."""

from collections import defaultdict
from pathlib import PurePosixPath


def chains(edges, nodes):
    """Follow exact symbol IDs, never join unrelated functions by file name."""
    outgoing = defaultdict(list)
    for i, edge in enumerate(edges):
        if edge["kind"] in {"HTTP 请求", "处理函数", "调用", "页面跳转"}:
            outgoing[edge["source"]].append(i)
    flows = []
    starts = sorted(
        (i for indexes in outgoing.values() for i in indexes),
        key=lambda i: {"HTTP 请求": 0, "页面跳转": 1, "处理函数": 2}.get(
            edges[i]["kind"], 3
        ),
    )
    covered = set()
    for start in starts:
        if start in covered:
            continue
        path = [start]
        seen = {edges[start]["source"]}
        while len(path) < 6:
            last = edges[path[-1]]
            seen.add(last["target"])
            candidates = [
                i
                for i in outgoing.get(last["target"], ())
                if edges[i]["target"] not in seen
                and (last["kind"] == "页面跳转") == (edges[i]["kind"] == "页面跳转")
            ]
            if not candidates:
                break
            path.append(min(candidates, key=lambda i: (i in covered, edges[i]["line"])))
        if len(path) < 2 and edges[start]["kind"] not in {"HTTP 请求", "页面跳转"}:
            continue
        covered.update(path)
        flows.append(
            {
                "id": str(start),
                "steps": [
                    dict(
                        edges[i],
                        source_label=nodes[edges[i]["source"]]["label"],
                        target_label=nodes[edges[i]["target"]]["label"],
                    )
                    for i in path
                ],
            }
        )
    return flows


def build(graph, areas=(), connections=(), *, manual=False):
    nodes = {n.get("id", n["path"]): n for n in graph["nodes"]}
    owners = {}
    modules = {}
    # Several tasks may legitimately share a file. Keep that file in its
    # static module so its raw import/call edges are not assigned arbitrarily.
    memberships = defaultdict(list)
    for area in areas:
        modules[area["id"]] = dict(
            area, category="业务模块", provenance="手动编辑" if manual else "AI"
        )
        for path in area["files"]:
            memberships[path].append(area["id"])
    owners.update({p: ids[0] for p, ids in memberships.items() if len(ids) == 1})
    titles = graph.get("titles", {})
    for group in graph["overview"]["modules"]:
        for path in group["files"]:
            if path in owners:
                continue
            file = PurePosixPath(path)
            key, label, category = group["id"], group["label"], group["category"]
            if any(part in {"tests", "__tests__", "test"} for part in file.parts[:-1]):
                key, label, category = ":tests", "自动化测试", "测试"
            elif file.suffix.lower() in {".html", ".htm"}:
                key, label, category = path, titles.get(path) or file.name, "网页"
            elif (
                file.parent.name in {"services", "features", "controllers", "handlers"}
                or (
                    file.suffix == ".java"
                    and category in {"API 接口", "业务服务", "外部服务"}
                )
                or key == ":root"
                or category == "页面区域"
            ):
                key = path
                label = titles.get(path) or file.stem
                if label in {"index", "page"}:
                    label = file.parent.name
            owners[path] = "static:" + key
            module = modules.setdefault(
                owners[path],
                dict(
                    id=owners[path],
                    label=label,
                    category=category,
                    provenance="静态",
                    files=[],
                    text="",
                ),
            )
            module["files"].append(path)

    edges = graph.get("edges", [])
    flows = (
        graph["architecture"]["flows"]
        if "architecture" in graph
        else chains(edges, nodes)
    )
    membership = defaultdict(list)
    for flow in flows:
        for step in flow["steps"]:
            membership[step["source"], step["target"], step["kind"]].append(flow["id"])
    links = {}
    for edge in edges:
        kind = edge["kind"]
        if kind == "定义":
            continue
        a, b = (owners[nodes[edge[k]]["path"]] for k in ("source", "target"))
        key = (a, b, kind, edge["inferred"])
        link = links.setdefault(
            key,
            dict(
                source=a,
                target=b,
                type=kind,
                label=kind,
                provenance="静态",
                confidence="推断" if edge["inferred"] else "源码",
                evidence=[],
                flow_ids=set(),
                description="",
            ),
        )
        link["evidence"].append(edge)
        link["flow_ids"].update(membership[edge["source"], edge["target"], kind])
    result = list(links.values())
    for link in result:
        link["flow_ids"] = sorted(link["flow_ids"])
        targets = list(
            dict.fromkeys(nodes[e["target"]]["label"] for e in link["evidence"])
        )
        link["description"] = "、".join(targets[:3]) + (
            " 等" if len(targets) > 3 else ""
        )
    # Describe observed interactions without guessing at business intent.
    neighbors = defaultdict(lambda: defaultdict(set))
    for link in result:
        a, b = link["source"], link["target"]
        if a == b:
            continue
        neighbors[a][link["type"]].add(b)
        neighbors[b]["上游"].add(a)
    for key, module in modules.items():
        if module["provenance"] != "静态":
            continue
        parts = []
        for kind, verb in (
            ("页面跳转", "可跳转至"),
            ("HTTP 请求", "请求路径匹配"),
            ("调用", "调用"),
            ("使用组件", "使用组件"),
            ("引用样式", "引用样式"),
            ("导入", "导入"),
            ("上游", "上游包括"),
        ):
            ids = neighbors[key].get(kind)
            if not ids:
                continue
            labels = sorted(modules[i]["label"] for i in ids)
            suffix = f" 等 {len(ids)} 个节点" if len(ids) > 2 else ""
            parts.append(verb + " " + "、".join(labels[:2]) + suffix)
        if parts:
            module["text"] = "，".join(parts) + "。"
    for link in connections:
        result.append(
            dict(
                source=link["source"],
                target=link["target"],
                type=link["type"],
                label=link["label"],
                description=link["description"],
                provenance="手动编辑" if manual else "AI",
                confidence=("原始依据" if link["evidence"] else "用户补充")
                if manual
                else "推断",
                evidence=link["evidence"],
                flow_ids=[],
            )
        )
    return {"nodes": list(modules.values()), "links": result, "flows": flows}
