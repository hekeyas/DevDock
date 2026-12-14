"""Page routes and request call sites, derived from the checkout without executing it."""

from collections import defaultdict, deque
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
import posixpath
import re


def auto_components(sources):
    components = {}
    for path, source in sources.items():
        if PurePosixPath(path).name != "components.d.ts":
            continue
        for name, ref in re.findall(
            r"""^\s*(\w+):\s*typeof import\(['"]([^'"]+\.vue)['"]\)""", source, re.M
        ):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), ref))
            if target in sources:
                components[name.lower()] = target
    return components


def vue_pages(sources):
    pages = {}
    for config, text in sources.items():
        if (
            PurePosixPath(config).name
            not in {"vite.config.ts", "vite.config.js", "vite.config.mts"}
            or "unplugin-vue-router" not in text
        ):
            continue
        root = posixpath.dirname(config)
        folder = re.search(
            r"""routesFolder\s*:\s*(?:\{\s*src\s*:\s*)?['"]([^'"]+)['"]""", text
        )
        base = (
            posixpath.normpath(
                posixpath.join(root, folder[1] if folder else "src/pages")
            )
            + "/"
        )
        excludes = re.search(
            r"routesFolder\s*:\s*\{[^}]*?exclude\s*:\s*\[([^\]]*)\]", text
        )
        patterns = re.findall(r"""['"]([^'"]+)['"]""", excludes[1]) if excludes else []
        declaration = re.search(r"""\bdts\s*:\s*['"]([^'"]+)['"]""", text)
        manifest = posixpath.join(
            root, declaration[1] if declaration else "typed-router.d.ts"
        )
        records = {}
        for line, row in enumerate(sources.get(manifest, "").splitlines(), 1):
            record = re.search(
                r"""RouteRecordInfo<\s*['"]([^'"]+)['"]\s*,\s*['"]([^'"]+)['"]""", row
            )
            if record:
                records[record[1].rstrip("/")] = (record[2], line, record[1])
        for path in sources:
            if not path.startswith(base) or not path.endswith((".vue", ".md")):
                continue
            rel = path[len(base) :]
            if any(fnmatchcase(rel, p) or fnmatchcase("/" + rel, p) for p in patterns):
                continue
            name = ("/" + rel.rsplit(".", 1)[0]).removesuffix("/index").rstrip("/")
            found = records.get(name)
            pages[path] = dict(
                route=found[0]
                if found
                else re.sub(r"\[([^\]]+)\]", r":\1", name) or "/",
                path=path,
                confirmed=bool(found),
                route_name=found[2] if found else None,
                router_config=config,
                evidence={
                    "path": manifest if found else config,
                    "line": found[1]
                    if found
                    else text[: folder.start()].count("\n") + 1
                    if folder
                    else 1,
                },
            )
    return pages


def navigation_target(pages, origin, site):
    value = site.get("url")
    if site.get("same") or (value or "").startswith(("?", "#")):
        return origin
    if not value or site["kind"] in {"back", "forward", "go"}:
        return None
    if site.get("named"):
        hits = [p for p in pages if p["route_name"] == value]
    else:
        if not value.startswith("/") or value.startswith("//"):
            return None
        url = re.split(r"[?#]", value, 1)[0].rstrip("/") or "/"
        hits = [p for p in pages if p["route"].rstrip("/") == url.rstrip("/")]
        if not hits:
            parts = url.strip("/").split("/")
            ranked = []
            for p in pages:
                pattern = p["route"].strip("/").split("/")
                if len(pattern) != len(parts):
                    continue
                literals = 0
                for part, rule in zip(parts, pattern):
                    if re.fullmatch(r":\w+", rule) and part:
                        continue
                    if part != rule or "{}" in part:
                        break
                    literals += 1
                else:
                    ranked.append((literals, p))
            hits = [p for score, p in ranked if score == max(s for s, _ in ranked)]
    return hits[0]["path"] if len(hits) == 1 else None


def build(sources, graph, facts):
    pages = vue_pages(sources)
    owner = {p: g["id"] for g in graph["overview"]["modules"] for p in g["files"]}
    nodes = {n["id"]: n for n in graph["nodes"]}
    outgoing = defaultdict(list)
    for e in graph["edges"]:
        outgoing[e["source"]].append(e)
    module_edges = {}
    for edge in graph["edges"]:
        a, b = (owner[nodes[edge[key]]["path"]] for key in ("source", "target"))
        if a != b and edge["kind"] not in {"定义", "处理函数"}:
            k = (a, b, edge["kind"])
            if k not in module_edges:
                module_edges[k] = dict(
                    source=a,
                    target=b,
                    label=edge["kind"],
                    inferred=edge["inferred"],
                    path=edge["path"],
                    line=edge["line"],
                    count=0,
                )
            module_edges[k]["count"] += 1
    global_requests = []
    for path, source in sources.items():
        if PurePosixPath(path).name not in {
            "main.ts",
            "main.js",
            "main.tsx",
            "main.jsx",
        }:
            continue
        for edge in graph["edges"]:
            if edge["kind"] == "HTTP 请求" and edge["path"] == path:
                global_requests.append(
                    dict(
                        endpoint=nodes[edge["target"]]["label"],
                        path=path,
                        line=edge["line"],
                        via=[],
                    )
                )
    sites = defaultdict(list)
    navigation = []
    configs = {p["router_config"] for p in pages.values()}

    def add_navigation(path, site, origin, candidates):
        value = site.get("url") or ""
        if value.startswith(("//", "https:", "http:", "mailto:", "tel:")):
            return
        navigation.append(
            dict(
                source=origin,
                target=navigation_target(candidates, origin, site),
                kind=site["kind"],
                event=site.get("event"),
                url=value,
                path=path,
                line=site["line"],
            )
        )

    for path, data in facts.items():
        for site in data.get("navigations", []):
            if site.get("guard"):
                roots = [
                    c
                    for c in configs
                    if not posixpath.dirname(c)
                    or path.startswith(posixpath.dirname(c) + "/")
                ]
                config = max(roots, key=len, default=None)
                add_navigation(
                    path,
                    site,
                    None,
                    [p for p in pages.values() if p["router_config"] == config],
                )
            else:
                symbol = path + ("#" + site["parent"] if site.get("parent") else "")
                sites[symbol].append((path, site))
    for page in pages.values():
        page["area"] = owner[page["path"]]
        candidates = [
            p for p in pages.values() if p["router_config"] == page["router_config"]
        ]
        queue = deque([(page["path"], ())])
        visited = set()
        requests = {}
        while queue:
            current, via = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            for source_path, site in sites[current]:
                add_navigation(source_path, site, page["path"], candidates)
            for e in outgoing[current]:
                dest = nodes[e["target"]]
                if e["kind"] == "HTTP 请求":
                    key = (dest["label"], e["path"], e["line"])
                    requests.setdefault(
                        key,
                        dict(
                            endpoint=dest["label"],
                            path=e["path"],
                            line=e["line"],
                            via=list(via),
                        ),
                    )
                elif e["kind"] in {"定义", "调用", "使用组件"}:
                    if (
                        dest["path"] in pages
                        and dest["path"] != page["path"]
                        and e["kind"] != "使用组件"
                    ):
                        continue
                    cross = dest["path"] != nodes[current]["path"]
                    if cross and len(via) >= 4:
                        continue
                    queue.append((dest["id"], (*via, dest["path"]) if cross else via))
        page["requests"] = sorted(
            requests.values(), key=lambda r: (bool(r["via"]), r["endpoint"], r["line"])
        )
    graph["navigation"] = navigation
    return (
        sorted(pages.values(), key=lambda p: p["route"]),
        list(module_edges.values()),
        global_requests,
    )
