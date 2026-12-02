"""Build a bounded static map of the current checkout, with source evidence."""

import ast
import hashlib
import json
import posixpath
import re
import subprocess
import tomllib
from collections import defaultdict, OrderedDict
from pathlib import Path, PurePosixPath
from threading import Lock

from app.services import local_git
from app.services.errors import DesktopError
from app.services.project_agent import allowed, snapshot

EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
SKIP = {
    "node_modules",
    "dist",
    "build",
    ".next",
    ".venv",
    "__pycache__",
    "coverage",
    "vendor",
}
MANIFESTS = {
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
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
        p for p in paths if PurePosixPath(p).suffix in EXTS and not p.endswith(".d.ts")
    ]
    sources = {}
    total = 0
    for path in candidates[:500]:
        try:
            value, _ = snapshot(root, path)
        except DesktopError:
            continue
        if value is None:
            continue
        total += len(value.encode())
        if total > 10 * 1024 * 1024:
            break
        sources[path] = value
    return sources, manifests, len(candidates) - len(sources)


def entrypoints(root, manifests):
    entries = []
    for path in manifests[:128]:
        filename = PurePosixPath(path).name
        if filename not in {"pyproject.toml", "package.json"}:
            continue
        try:
            source, _ = snapshot(root, path)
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
    sources, manifests, skipped = collect(root)
    entries = entrypoints(root, manifests)
    digest = hashlib.sha256(
        json.dumps([manifests, skipped, entries], ensure_ascii=False).encode()
    )
    for path, src in sources.items():
        digest.update(path.encode() + b"\0" + src.encode() + b"\0")
    version = digest.hexdigest()[:24]
    key = (str(root), version)
    with _lock:
        if key in _cache:
            return _cache[key]
    facts = {p: py_facts(s) for p, s in sources.items() if p.endswith(".py")}
    scripts = [
        {"path": p, "source": s} for p, s in sources.items() if not p.endswith(".py")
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
                (item["path"], result)
                for item, result in zip(scripts, json.loads(run.stdout), strict=True)
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            raise DesktopError(
                "TypeScript 分析器启动失败，请检查 Node.js 并安装前端依赖。", 503
            ) from None
    graph = link(facts)
    graph.update(
        version=version,
        entries=entries,
        manifests=manifests,
        skipped=skipped,
        files=len(sources),
        languages={"Python": len(facts) - len(scripts), "JS / TS": len(scripts)},
    )
    with _lock:
        _cache[key] = graph
        if len(_cache) > 4:
            _cache.popitem(last=False)
    return graph


def link(facts):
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
        elif spec.startswith("@/"):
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

    for path, f in facts.items():
        aliases = {}
        for imp in f["imports"]:
            spec = imp["spec"]
            target = resolve(path, spec)
            parent = imp.get("parent", "")
            if target:
                edge(path, target, "导入", path, imp["line"], spec.startswith("@/"))
            for local, external in imp["bindings"]:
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
            pending.append((path, req))
    for path, req in pending:
        for target in routes.get(req["verb"] + " " + req["path"], []):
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


def excerpt(root, path, line, version):
    graph = build(root)
    focus(graph, path, version)
    if not any(n["kind"] == "file" and n["id"] == path for n in graph["nodes"]):
        raise DesktopError("此路径不在当前图中。", 404)
    source, _ = snapshot(root, path)
    if source is None:
        raise DesktopError("文件已移除，请刷新项目脉络图。", 409)
    lines = source.splitlines()
    if line < 1 or line > max(1, len(lines)):
        raise DesktopError("源码行号无效。", 422)
    start = max(1, line - 4)
    return {"start": start, "lines": lines[start - 1 : line + 4]}
