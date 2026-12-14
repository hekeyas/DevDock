"""Summarize the working tree using directory boundaries and observed references."""

import posixpath
import re
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import PurePosixPath
from urllib.parse import unquote

from app.services import java_map
from app.services.errors import DesktopError
from app.services.project_agent import snapshot


class HtmlReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.in_title = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        attrs = dict(attrs)
        if tag == "a":
            target, kind = attrs.get("href"), "页面跳转"
        elif tag == "link" and "stylesheet" in (attrs.get("rel") or "").lower().split():
            target, kind = attrs.get("href"), "引用样式"
        elif tag == "script":
            target, kind = attrs.get("src"), "加载脚本"
        else:
            return
        if target and not re.match(
            r"^(?:[a-z][a-z0-9+.-]*:|//|#)", target.strip(), re.I
        ):
            self.links.append((target.strip(), kind, self.getpos()[0]))

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def web_edges(sources):
    edges = {}
    titles = {}
    for path, text in sources.items():
        if PurePosixPath(path).suffix.lower() not in {".html", ".htm"}:
            continue
        page = HtmlReferences()
        try:
            page.feed(text)
            page.close()
        except (ValueError, AssertionError):
            continue
        titles[path] = " ".join(page.title.split())[:120]
        for ref, kind, line in page.links:
            target = unquote(re.split(r"[?#]", ref, 1)[0])
            if not target:
                continue
            base = "" if target.startswith("/") else posixpath.dirname(path)
            dest = posixpath.normpath(posixpath.join(base, target.lstrip("/")))
            if dest not in sources:
                dest = posixpath.join(dest, "index.html")
            if dest in sources:
                edges.setdefault(
                    (path, dest, kind),
                    dict(
                        source=path,
                        target=dest,
                        kind=kind,
                        path=path,
                        line=line,
                        inferred=target.startswith("/"),
                    ),
                )
    return list(edges.values()), titles


def introduction(root, path):
    try:
        text, _ = snapshot(root, path)
    except DesktopError:
        return ""
    for para in re.split(r"\n\s*\n", (text or "")[:8000]):
        para = re.sub(r"\*\*(.+?)\*\*", r"\1", para.strip())
        if para and para[0].isalnum() and not para.startswith(("http:", "https:")):
            return " ".join(para.split())[:300]
    return ""


DIRECTORY_NAMES = {
    "frontend": "前端界面",
    "backend": "后端服务",
    "client": "客户端",
    "server": "服务端",
    "api": "接口",
    "services": "业务服务",
    "components": "界面组件",
    "tests": "测试",
    "scripts": "项目脚本",
    "styles": "页面样式",
    "pages": "页面",
    "lib": "公共库",
    "app": "应用",
    "skills": "Agent 技能",
}
ENTRY_NAMES = (
    "index.html",
    "__main__.py",
    "main.py",
    "main.ts",
    "main.tsx",
    "page.tsx",
    "app.py",
    "index.ts",
    "index.js",
    "index.htm",
    "main.go",
    "main.rs",
)


def group_for(path, shared):
    parts = PurePosixPath(path).parts[len(shared) :]
    parents = list(parts[:-1])
    while parents and parents[0] in {"src", "packages", "apps"}:
        parents.pop(0)
    if parents:
        prefix = "/".join((*shared, *parts[: len(parts) - len(parents)]))
        return prefix, DIRECTORY_NAMES.get(parents[0].lower(), parents[0])
    suffix = PurePosixPath(path).suffix.lower()
    if suffix in {".html", ".htm"}:
        return ":pages", "网页"
    if suffix == ".css":
        return ":styles", "页面样式"
    if shared:
        return "/".join(shared), shared[-1]
    return ":root", "根目录代码"


def summarize(sources, graph, description, titles, java=None):
    java = java or {}
    grouped = {}
    owner = {}
    shared = ()
    if sources:
        shared = PurePosixPath(posixpath.commonpath(list(sources))).parts
        if len(sources) == 1:
            shared = shared[:-1]
    vue = any(p.endswith(".vue") for p in sources)
    react = any(p.endswith((".tsx", ".jsx")) for p in sources)
    api = any(n["kind"] == "route" for n in graph["nodes"])
    project_type = (
        "全栈应用"
        if api and (vue or react)
        else "Vue 前端"
        if vue
        else "React 前端"
        if react
        else java_map.project_type(java)
        if java
        else "API 服务"
        if api
        else "静态网站"
        if titles
        else "CLI / 库"
    )
    next_apps = {
        p.rpartition("/app/")[0] + "/app"
        for p in sources
        if "/app/" in p and p.endswith(("/page.tsx", "/page.jsx"))
    }
    next_apps.update(
        {"app"}
        if any(
            p.startswith("app/") and p.endswith(("/page.tsx", "/page.jsx"))
            for p in sources
        )
        else set()
    )
    route_files = {n["path"] for n in graph["nodes"] if n["kind"] == "route"}
    for path in sources:
        key, label = group_for(path, shared)
        parts = PurePosixPath(path).parts
        category = "代码模块"
        for marker in ("pages", "views", "app"):
            if path in java or not (vue or react) or marker not in parts[:-1]:
                continue
            at = parts.index(marker)
            if marker == "app" and "/".join(parts[: at + 1]) not in next_apps:
                continue
            category = "页面区域"
            stop = min(at + 2, len(parts) - 1)
            key = "/".join(parts[:stop])
            label = parts[stop - 1] if stop > at + 1 else "顶层页面"
            break
        if path in java:
            key, label, category = java_map.module(path, java[path])
        elif category == "代码模块":
            if path in route_files:
                category = "API 接口"
                key = ":api:" + path.rpartition("/")[0]
                label = path.rpartition("/")[0] or "接口入口"
            elif path.endswith((".html", ".htm")) and not (vue or react):
                category = "网页导航"
            elif (
                "__main__.py" == parts[-1]
                or "cli" in parts[:-1]
                or "commands" in parts[:-1]
            ):
                category = "命令入口"
                key = ":cli"
                label = "命令入口"
        if key.endswith(("/components", "/store", "/utils", "/composables")):
            category = "共享实现"
        elif key.startswith("test") or "/tests" in key:
            category = "测试"
        group = grouped.setdefault(
            key, dict(id=key, label=label, category=category, files=[])
        )
        group["files"].append(path)
        owner[path] = key
    node_paths = {n["id"]: n["path"] for n in graph["nodes"]}
    pairs = defaultdict(Counter)
    for edge in graph["edges"]:
        a, b = (owner[node_paths[edge[k]]] for k in ("source", "target"))
        if a != b:
            kind = edge["kind"] + ("（推断）" if edge["inferred"] else "")
            pairs[a, b][kind] += 1
    entries = sorted(
        (
            p
            for p in sources
            if PurePosixPath(p).name.lower() in ENTRY_NAMES
            and not {"tests", "test"}.intersection(PurePosixPath(p).parts)
        ),
        key=lambda p: (
            p.count("/"),
            ENTRY_NAMES.index(PurePosixPath(p).name.lower()),
            p,
        ),
    )
    java_entries = [p for p, f in java.items() if f.get("entry") and not f["test"]]
    entries.extend(java_entries or [p for p, f in java.items() if f["routes"]])
    if not description and entries and entries[0] in titles:
        home = entries[0]
        pages = {
            e["target"]
            for e in graph["edges"]
            if e["source"] == home and e["kind"] == "页面跳转" and e["target"] != home
        }
        title = titles[home] or home
        description = f"网站首页为「{title}」（{home}）。"
        if pages:
            description += f"从首页可直接进入 {len(pages)} 个站内页面。"
    for group in grouped.values():
        group["files"].sort(
            key=lambda p: (
                not p.endswith(("/index.vue", "/page.tsx")),
                not p.endswith((".vue", ".tsx")),
                p.count("/"),
                p,
            )
        )
        entry = group["files"][0]
        if group["category"] == "页面区域" and entry == group["id"] + "/index.vue":
            title = re.search(
                r'<(?:base-page|BasePage)\b[^>]*?\s+title=["\']([^"\']{1,60})["\']',
                sources[entry],
            )
            if title:
                group["label"] = title[1]
    modules = sorted(grouped.values(), key=lambda g: (-len(g["files"]), g["id"]))
    links = [
        dict(
            source=a,
            target=b,
            kinds=[k for k, _ in counts.most_common()],
            count=sum(counts.values()),
        )
        for (a, b), counts in pairs.items()
    ]
    return dict(
        project_type=project_type,
        description=description,
        modules=modules,
        entries=entries,
        links=sorted(links, key=lambda e: (-e["count"], e["source"], e["target"])),
    )
