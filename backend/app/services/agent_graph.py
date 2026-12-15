"""Small, queryable views of a checkout's current functional and static graphs."""

import re
from collections import defaultdict

from app.services.agent_files import eligible
from app.services.errors import DesktopError


def terms(value):
    text = value.casefold()
    words = set(re.findall(r"[a-z0-9_./-]{2,}", text))
    for part in re.findall(r"[\u3400-\u9fff]+", text):
        words.update(part[i : i + 2] for i in range(len(part) - 1))
    return words


def score(query, tokens, title, body):
    name = title.casefold()
    return (
        (40 if name and name in query else 0)
        + (20 if query and query in name else 0)
        + 4 * len(tokens.intersection(terms(name)))
        + len(tokens.intersection(terms(body)))
    )


class TaskMap:
    def __init__(self, graph, report=None, *, feature=None):
        self.version = graph.get("version")
        self.revision = (report or {}).get("revision")
        self.stale = bool(report and report.get("stale"))
        self.source = (
            ("用户图谱" if report.get("manual") else "功能图谱")
            if report
            else "静态线索"
        )
        if not self.version:
            self.source = "文件清单"
        fallback = graph.get("source_clues", {})
        items = report["areas"] if report else fallback.get("items", [])
        self.links = report["connections"] if report else fallback.get("links", [])
        self.items = {item["id"]: item for item in items}
        self.focus = feature
        if feature and feature not in self.items:
            raise DesktopError("选中的功能已变化，请重新在图谱中选择。", 409)
        self.nodes = {n["id"]: n for n in graph.get("nodes", [])}
        self.related = defaultdict(list)
        for edge in graph.get("edges", []):
            a = self.nodes.get(edge["source"])
            b = self.nodes.get(edge["target"])
            if not a or not b or a["path"] == b["path"]:
                continue
            for here, other, direction in ((a, b, "出"), (b, a, "入")):
                if eligible(other["path"]) and len(self.related[here["path"]]) < 16:
                    self.related[here["path"]].append(
                        {
                            "direction": direction,
                            "kind": edge["kind"],
                            "path": other["path"],
                            "line": other.get("line", 1),
                            "inferred": bool(edge.get("inferred")),
                        }
                    )

    def lookup(self, text, active_file=None, *, initial=False):
        query = text[:500].strip().casefold()
        tokens = terms(query)
        exact = (
            self.focus
            if initial and self.focus
            else text
            if text in self.items
            else None
        )
        ranking = []
        for key, item in self.items.items():
            files = [
                p
                for p in dict.fromkeys([item.get("path"), *item.get("files", [])])
                if p and eligible(p)
            ]
            title = item.get("title") or key
            value = score(
                query,
                tokens,
                title,
                (item.get("text") or "")[:450] + " " + " ".join(files[:8]),
            )
            if active_file and active_file in files:
                value += 35
            if key == exact:
                value += 10000
            ranking.append(
                (
                    value,
                    key,
                    {
                        "id": key,
                        "title": title[:160],
                        "description": (item.get("text") or "")[:240],
                        "files": [] if self.stale else files[:8],
                        "line": None if self.stale else item.get("line"),
                    },
                )
            )
        ranking.sort(key=lambda r: -r[0])
        matches = [
            item
            for value, key, item in ranking
            if (key == exact if exact else value > 0)
        ][:4]
        fallback = not matches and (initial or not query)
        if fallback:
            matches = [item for _, _, item in ranking[:3]]
        selected = {m["id"] for m in matches}
        links = []
        for link in self.links:
            a, b = link["source"], link["target"]
            if (
                not selected.intersection((a, b))
                or a not in self.items
                or b not in self.items
            ):
                continue
            refs = (
                []
                if self.stale
                else [
                    {"path": ref["path"], "line": ref.get("line", 1)}
                    for ref in link.get("evidence", [])
                    if ref.get("path") and eligible(ref["path"])
                ][:2]
            )
            links.append(
                {
                    "source": self.items[a]["title"][:160],
                    "source_id": a,
                    "target": self.items[b]["title"][:160],
                    "target_id": b,
                    "label": (link.get("label") or link.get("kind") or "关联")[:100],
                    "description": (link.get("description") or "")[:160],
                    "evidence": refs,
                }
            )
            if len(links) >= 10:
                break
        symbols = []
        if query:
            for node in self.nodes.values():
                label = node.get("label") or node["path"]
                if len(label) > 1 and (
                    query in label.casefold()
                    or label.casefold() in query
                    or query in node["path"].casefold()
                ):
                    if eligible(node["path"]):
                        symbols.append(
                            {
                                "label": label[:160],
                                "path": node["path"],
                                "line": node.get("line", 1),
                            }
                        )
                        if len(symbols) >= 8:
                            break
        paths = list(
            dict.fromkeys(
                [
                    *([active_file] if active_file else []),
                    *(s["path"] for s in symbols),
                    *(p for task in matches for p in task["files"]),
                    *(ref["path"] for link in links for ref in link["evidence"]),
                ]
            )
        )
        return {
            "source": self.source,
            "fallback": fallback,
            "version": self.version,
            "revision": self.revision,
            "stale": self.stale,
            "tasks": matches,
            "links": links,
            "symbols": symbols,
            "references": [
                {"from": p, **edge}
                for p in paths[:4]
                for edge in self.related.get(p, ())[:4]
            ],
        }
