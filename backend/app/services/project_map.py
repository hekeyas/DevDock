"""Build a bounded static map of the current checkout, with source evidence."""

import ast
import hashlib
import json
import posixpath
import re
import subprocess
import tomllib
from collections import Counter, defaultdict, OrderedDict
from pathlib import Path, PurePosixPath
from threading import Lock

from app.services import (
    architecture,
    feature_map,
    java_map,
    local_git,
    map_overview,
    page_contracts,
    source_features,
    source_index,
)
from app.services.errors import DesktopError
from app.services.agent_files import allowed, snapshot

EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue"}
MAP_FILE_LIMIT = 256 * 1024
WEB_EXTS = {".html", ".htm", ".css"}
SOURCE_EXTS = EXTS | WEB_EXTS | {".java"} | source_index.LANGUAGES.keys()
SKIP = {
    "node_modules",
    "dist",
    "build",
    ".next",
    ".venv",
    "__pycache__",
    "coverage",
    "vendor",
    "target",
    ".gradle",
}
MANIFESTS = {
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Dockerfile",
}
TS_SCRIPT = Path(__file__).resolve().parents[2] / "analysis/typescript.cjs"
_cache = OrderedDict()
_lock = Lock()


def py_facts(source):
    facts = {"defs": [], "imports": [], "calls": [], "routes": []}
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return {**facts, "invalid": True}
    routers = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
            if ast.unparse(n.value.func).split(".")[-1] in {"APIRouter", "FastAPI"}:
                prefix = next(
                    (kw.value for kw in n.value.keywords if kw.arg == "prefix"), None
                )
                if (
                    prefix is None
                    or isinstance(prefix, ast.Constant)
                    and isinstance(prefix.value, str)
                ):
                    for t in n.targets:
                        if isinstance(t, ast.Name):
                            routers[t.id] = prefix.value if prefix else ""

    def visit(n, parent):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbol = ".".join(filter(None, (parent, n.name)))
            facts["defs"].append(
                {
                    "id": symbol,
                    "parent": parent,
                    "line": n.lineno,
                    "kind": "class" if isinstance(n, ast.ClassDef) else "function",
                }
            )
            parent = symbol
            for dec in n.decorator_list:
                if (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and isinstance(dec.func.value, ast.Name)
                ):
                    verb = dec.func.attr.upper()
                    if (
                        dec.func.value.id in routers
                        and verb in {"GET", "PUT", "POST", "PATCH", "DELETE"}
                        and dec.args
                        and isinstance(dec.args[0], ast.Constant)
                        and isinstance(dec.args[0].value, str)
                    ):
                        facts["routes"].append(
                            {
                                "parent": parent,
                                "verb": verb,
                                "path": routers[dec.func.value.id] + dec.args[0].value,
                                "line": dec.lineno,
                            }
                        )
        if isinstance(n, ast.Import):
            for alias in n.names:
                facts["imports"].append(
                    {
                        "spec": alias.name,
                        "bindings": [[alias.asname or alias.name, "*"]],
                        "line": n.lineno,
                        "parent": parent,
                    }
                )
        if isinstance(n, ast.ImportFrom):
            facts["imports"].append(
                {
                    "spec": "." * n.level + (n.module or ""),
                    "bindings": [[a.asname or a.name, a.name] for a in n.names],
                    "line": n.lineno,
                    "parent": parent,
                }
            )
        if isinstance(n, ast.Call) and isinstance(n.func, (ast.Name, ast.Attribute)):
            target = ast.unparse(n.func)
            if len(target) < 200:
                facts["calls"].append(
                    {"parent": parent, "target": target, "line": n.lineno}
                )
        for child in ast.iter_child_nodes(n):
            visit(child, parent)

    try:
        visit(tree, "")
    except RecursionError:
        return {"defs": [], "imports": [], "calls": [], "routes": [], "invalid": True}
    return facts


def collect(root):
    local_git.verify_checkout(root)
    listed = local_git.run_git(
        root, "ls-files", "--cached", "--others", "--exclude-standard", "-z"
    ).stdout.split("\0")
    paths = sorted(
        {
            p
            for p in listed
            if allowed(p) and not SKIP.intersection(PurePosixPath(p).parts)
        }
    )
    manifests = [p for p in paths if PurePosixPath(p).name in MANIFESTS]
    candidates = [
        p
        for p in paths
        if PurePosixPath(p).suffix.lower() in SOURCE_EXTS
        and PurePosixPath(p).name not in MANIFESTS
        and (
            not p.endswith(".d.ts")
            or PurePosixPath(p).name in {"typed-router.d.ts", "components.d.ts"}
        )
    ]
    sources = {}
    total = 0
    candidates.sort(key=source_index.priority)
    for path in candidates[:500]:
        try:
            value, _ = snapshot(root, path, limit=MAP_FILE_LIMIT)
        except DesktopError:
            continue
        if value is None:
            continue
        total += len(value.encode())
        if total > 10 * 1024 * 1024:
            break
        sources[path] = value
    # Vite commonly writes these two declarations into gitignored paths. Only
    # include explicitly configured in-repo .d.ts files, with the same read checks.
    for config, text in list(sources.items()):
        if not PurePosixPath(config).name.startswith("vite.config."):
            continue
        for match in re.finditer(r"""\bdts\s*:\s*['"]([^'"]+\.d\.ts)['"]""", text):
            target = str(PurePosixPath(config).parent / match[1])
            if target in sources or PurePosixPath(target).name not in {
                "components.d.ts",
                "typed-router.d.ts",
            }:
                continue
            try:
                content, _ = snapshot(root, target, limit=MAP_FILE_LIMIT)
            except DesktopError:
                continue
            if (
                content
                and len(sources) < 500
                and total + len(content.encode()) <= 10 * 1024 * 1024
            ):
                sources[target] = content
                total += len(content.encode())
    readme = next((p for p in paths if p.casefold() == "readme.md"), None)
    inventory = dict(
        Counter(PurePosixPath(p).suffix.lower() or "(无后缀)" for p in paths)
    )
    return sources, manifests, len(set(candidates) - sources.keys()), readme, inventory


def entrypoints(root, manifests):
    entries = []
    for path in manifests[:128]:
        filename = PurePosixPath(path).name
        if filename not in {"pyproject.toml", "package.json"}:
            continue
        try:
            source, _ = snapshot(root, path, limit=MAP_FILE_LIMIT)
            if not source:
                continue
            if filename == "package.json":
                package = json.loads(source)
                scripts = package.get("scripts", {})
            else:
                scripts = tomllib.loads(source).get("project", {}).get("scripts", {})
            if isinstance(scripts, dict):
                entries.extend(
                    {"path": path, "name": name, "command": command[:512]}
                    for name, command in list(scripts.items())[:50]
                    if isinstance(command, str)
                )
        except (DesktopError, ValueError, AttributeError, RecursionError):
            continue
    return entries


def build(root):
    sources, manifests, skipped, readme, inventory = collect(root)
    entries = entrypoints(root, manifests)
    description = map_overview.introduction(root, readme) if readme else ""
    digest = hashlib.sha256(
        json.dumps(
            [manifests, skipped, entries, description, inventory], ensure_ascii=False
        ).encode()
    )
    for path, src in sources.items():
        digest.update(path.encode() + b"\0" + src.encode() + b"\0")
    version = digest.hexdigest()[:24]
    key = (str(root), version)
    with _lock:
        if key in _cache:
            return _cache[key]
    facts = {p: py_facts(s) for p, s in sources.items() if p.lower().endswith(".py")}
    python_count = len(facts)
    warnings = []
    scripts = [
        {"path": p, "source": s}
        for p, s in sources.items()
        if PurePosixPath(p).suffix.lower() in EXTS - {".py"}
    ]
    if scripts:
        try:
            run = subprocess.run(
                ["node", str(TS_SCRIPT)],
                input=json.dumps(scripts),
                capture_output=True,
                text=True,
                timeout=35,
                check=True,
            )
            facts.update(
                {
                    item["path"]: result
                    for item, result in zip(
                        scripts, json.loads(run.stdout), strict=True
                    )
                }
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            warnings.append(
                "JS / TS 解析器不可用，已使用基础索引。请检查 Node.js 和前端依赖。"
            )
    java = java_map.analyze(sources)
    java_count = sum(p.lower().endswith(".java") for p in sources)
    if java_count and not java:
        warnings.append("Java 解析器不可用，已使用基础索引。请同步后端依赖并重启。")
    facts.update(java)
    web = [p for p in sources if PurePosixPath(p).suffix.lower() in WEB_EXTS]
    for path in web:
        facts[path] = {"defs": [], "imports": [], "calls": []}
    generic = [p for p in sources if p not in facts]
    facts.update(source_index.index(sources, generic))
    more_languages = Counter(
        language
        for p in generic
        if (language := source_index.LANGUAGES.get(PurePosixPath(p).suffix.lower()))
    )
    graph = link(facts, sources)
    graph["sections"] = {
        p: f["sections"] for p, f in facts.items() if f.get("sections")
    }
    web_edges, titles = map_overview.web_edges(sources)
    graph["edges"].extend(web_edges)
    graph["overview"] = map_overview.summarize(
        sources, graph, description, titles, java
    )
    graph["pages"], graph["module_edges"], graph["global_requests"] = (
        page_contracts.build(sources, graph, facts)
    )
    graph["source_clues"] = feature_map.build(sources, graph)
    if more_languages and graph["overview"]["project_type"] == "CLI / 库":
        graph["overview"]["project_type"] = " / ".join(more_languages) + " 项目"
    source_features.extend(graph, facts, sources, set(generic))
    graph["titles"] = {
        **titles,
        **{
            item["path"]: item["title"]
            for item in graph["source_clues"]["items"]
            if item["path"] in java
        },
    }
    graph["architecture"] = architecture.build(graph)
    graph.update(
        warnings=warnings,
        inventory=inventory,
        version=version,
        entries=entries,
        manifests=manifests,
        skipped=skipped,
        files=len(sources),
        languages={
            "Python": python_count,
            "Java": java_count,
            **more_languages,
            "JS / TS": sum(not f["path"].endswith(".vue") for f in scripts),
            "Vue": sum(f["path"].endswith(".vue") for f in scripts),
            "HTML / CSS": len(web),
        },
    )
    if warnings:
        # Retry missing tools on refresh and keep degraded agent reports separate.
        digest.update(json.dumps(warnings).encode())
        graph["version"] = digest.hexdigest()[:24]
        return graph
    with _lock:
        _cache[key] = graph
        if len(_cache) > 4:
            _cache.popitem(last=False)
    return graph


def link(facts, sources=None):
    nodes = {}
    edges = {}
    modules = defaultdict(list)
    routes = defaultdict(list)
    pending = []
    defaults = {}

    def symbol(path, name):
        return path + "#" + name if name else path

    def node(path, name, label, kind, line):
        key = symbol(path, name)
        nodes[key] = {
            "id": key,
            "path": path,
            "label": label,
            "kind": kind,
            "line": line,
        }
        return key

    def edge(a, b, kind, path, line, inferred=False):
        if a in nodes and b in nodes:
            edges.setdefault(
                (a, b, kind),
                {
                    "source": a,
                    "target": b,
                    "kind": kind,
                    "path": path,
                    "line": line,
                    "inferred": inferred,
                },
            )

    for path, f in facts.items():
        node(path, "", path, "file", 1)
        if path.endswith(".py"):
            mod = path[:-3].removesuffix("/__init__").split("/")
            for i in range(len(mod)):
                modules[".".join(mod[i:])].append(path)
        for d in f["defs"]:
            dest = node(path, d["id"], d["id"], d["kind"], d["line"])
            edge(symbol(path, d["parent"]), dest, "定义", path, d["line"])
            if d.get("default"):
                defaults[path] = dest
        for r in f.get("routes", []):
            label = r["verb"] + " " + r["path"]
            dest = node(path, "route:" + label, label, "route", r["line"])
            routes[re.sub(r"\{[^}]*\}", "{}", label)].append(dest)
            edge(dest, symbol(path, r["parent"]), "处理函数", path, r["line"])

    def resolve(path, spec):
        if path.endswith(".py"):
            dots = len(spec) - len(spec.lstrip("."))
            if dots:
                base = PurePosixPath(path).parent
                for _ in range(dots - 1):
                    base = base.parent
                part = str(base.joinpath(*spec[dots:].split(".")))
                return next(
                    (v for v in (part + ".py", part + "/__init__.py") if v in facts),
                    None,
                )
            matches = modules.get(spec, [])
            return matches[0] if len(matches) == 1 else None
        if spec.startswith("."):
            base = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
        elif spec.startswith(("@/", "~/")):
            prefix = path.partition("src/")[0]
            base = prefix + "src/" + spec[2:]
        else:
            return None
        return next(
            (
                v
                for v in [base]
                + [base + e for e in sorted(EXTS - {".py"})]
                + [base + "/index" + e for e in sorted(EXTS - {".py"})]
                if v in facts
            ),
            None,
        )

    auto_components = page_contracts.auto_components(sources or {})
    page_routes = defaultdict(list)
    for path in facts:
        if (
            path.endswith(".vue")
            and "/pages/" in "/" + path
            and "/components/" not in path
        ):
            page = ("/" + path).split("/pages/", 1)[1][:-4]
            page = ("/" + page).removesuffix("/index").rstrip("/") or "/"
            page_routes[re.sub(r"\[[^/\]]+\]", "{}", page)].append(path)
    for path, f in facts.items():
        for relation in f.get("resolved", []):
            edge(*relation)
        for nav in f.get("navigations", []):
            if (
                nav.get("guard")
                or nav.get("named")
                or not (nav.get("url") or "").startswith("/")
            ):
                continue
            url = re.split(r"[?#]", nav["url"], 1)[0].rstrip("/") or "/"
            targets = page_routes[url]
            if len(targets) == 1:
                edge(path, targets[0], "页面跳转", path, nav["line"], True)
        aliases = {}
        components = {}
        for imp in f["imports"]:
            spec = imp["spec"]
            target = resolve(path, spec)
            parent = imp.get("parent", "")
            if target:
                edge(
                    path,
                    target,
                    "导入",
                    path,
                    imp["line"],
                    spec.startswith(("@/", "~/")),
                )
            for local, external in imp["bindings"]:
                if target and target.endswith(".vue") and external == "default":
                    components[local.replace("-", "").lower()] = (
                        target,
                        spec.startswith(("@/", "~/")),
                    )
                sub = (
                    resolve(path, spec + ("" if spec.endswith(".") else ".") + external)
                    if path.endswith(".py") and external != "*"
                    else None
                )
                if sub:
                    aliases[parent, local] = sub
                    edge(path, sub, "导入", path, imp["line"])
                elif target:
                    aliases[parent, local] = (
                        defaults.get(target)
                        if external == "default"
                        else symbol(target, external if external != "*" else "")
                    )
        for tag in f.get("tags", []):
            binding = components.get(tag["name"].replace("-", "").lower())
            if not binding and tag["name"].replace("-", "").lower() in auto_components:
                binding = (auto_components[tag["name"].replace("-", "").lower()], True)
            if binding:
                edge(path, binding[0], "使用组件", path, tag["line"], binding[1])
        for c in f["calls"]:
            orig = c["parent"]
            name = c["target"]
            context = orig
            while True:
                local = symbol(path, ".".join(filter(None, (context, name))))
                if local in nodes:
                    break
                local = None
                for (scope, alias), target in aliases.items():
                    if (
                        scope == context
                        and target
                        and (name == alias or name.startswith(alias + "."))
                    ):
                        rest = name[len(alias) :].lstrip(".")
                        local = (
                            target + ("." if "#" in target else "#") + rest
                            if rest
                            else target
                        )
                        break
                if local or not context:
                    break
                context = context.rpartition(".")[0]
            if local in nodes and nodes[local]["kind"] != "file":
                edge(symbol(path, orig), local, "调用", path, c["line"])
        for req in f.get("requests", []):
            address = req["path"]
            if req.get("client") and address.startswith("/"):
                for imp in f["imports"]:
                    if [req["client"], "default"] in imp["bindings"]:
                        provider = resolve(path, imp["spec"])
                        config = facts.get(provider, {}).get("client")
                        if config:
                            address = config["base"].rstrip("/") + address
                            break
            pending.append((path, {**req, "path": address}))
    for path, req in pending:
        label = req["verb"] + " " + req["path"]
        matches = routes.get(label, [])
        if not matches:
            endpoint = node(path, "http:" + label, label, "endpoint", req["line"])
            edge(
                symbol(path, req["parent"]),
                endpoint,
                "HTTP 请求",
                path,
                req["line"],
                req.get("inferred", False),
            )
        for target in matches:
            edge(
                symbol(path, req["parent"]),
                target,
                "HTTP 请求",
                path,
                req["line"],
                True,
            )
    return {
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
        "invalid": [p for p, f in facts.items() if f.get("invalid")],
    }


def focus(graph, node_id, version):
    if graph["version"] != version:
        raise DesktopError("工作区已变化，请刷新项目脉络图后重新选择节点。", 409)
    nodes = {n["id"]: n for n in graph["nodes"]}
    if node_id not in nodes:
        raise DesktopError("当前仓库没有此节点。", 404)
    rel = []
    for e in graph["edges"]:
        if node_id not in (e["source"], e["target"]):
            continue
        other = nodes[e["target"] if e["source"] == node_id else e["source"]]
        rel.append(
            {
                "kind": e["kind"],
                "direction": "出" if e["source"] == node_id else "入",
                "node": other["label"],
                "path": other["path"],
                "line": e["line"],
                "evidence": e["path"],
                "inferred": e["inferred"],
            }
        )
    rel.sort(key=lambda r: r["kind"] == "定义")
    return {"node": nodes[node_id], "relations": rel[:24]}


def excerpt(root, path, line, version, *, radius=4):
    graph = build(root)
    focus(graph, path, version)
    if not any(n["kind"] == "file" and n["id"] == path for n in graph["nodes"]):
        raise DesktopError("此路径不在当前图中。", 404)
    source, _ = snapshot(root, path, limit=MAP_FILE_LIMIT)
    if source is None:
        raise DesktopError("文件已移除，请刷新项目脉络图。", 409)
    lines = source.splitlines()
    if line < 1 or line > max(1, len(lines)):
        raise DesktopError("源码行号无效。", 422)
    start = max(1, line - radius)
    return {"start": start, "lines": lines[start - 1 : line + radius]}
