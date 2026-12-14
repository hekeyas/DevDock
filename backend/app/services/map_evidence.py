"""Build a byte-bounded, source-addressable packet without a model planning round."""

from collections import defaultdict
import heapq
import json
from pathlib import PurePosixPath
import re

from app.services import agent_progress
from app.services.errors import DesktopError
from app.services.project_agent import snapshot
from app.services.project_map import MAP_FILE_LIMIT

PACKET_BYTES = 144 * 1024
SNIPPET_CHARS = 500
SOURCE_KEY = "源码依据（每行以证据编号开头）"


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def size(value):
    return len(encode(value).encode())


# These are pointers to the sampled lines, never evidence of a relationship
# on their own. Keep unqualified object keys separate from attribute reads.
FIELD = re.compile(r"(?:\.|->)([^\W\d]\w{2,63})\b(?!\s*\()")
ASSIGN = re.compile(r"\s*=(?!=|>)")
OBJECT_KEY = re.compile(r"[{,]\s*([^\W\d]\w{2,63})\s*(?=[:,}])")


def field_hints(packet):
    """Find possible producers and consumers without another model round."""
    writes, reads = defaultdict(dict), defaultdict(dict)
    for path, snippet in packet.items():
        if AUXILIARY.search(path):
            continue
        for row in snippet.split("\n"):
            key, _, code = row.partition(" ")
            if not code or BOILERPLATE.match(code.lstrip()):
                continue
            for name in OBJECT_KEY.findall(code):
                writes[name].setdefault(path, key)
            for match in FIELD.finditer(code):
                name = match.group(1)
                if ASSIGN.match(code, match.end()):
                    writes[name][path] = key
                else:
                    reads[name].setdefault(path, key)
    hints = {}
    for name in sorted(writes.keys() & reads.keys(), key=lambda k: (len(reads[k]), k)):
        if len(writes[name].keys() | reads[name].keys()) < 2:
            continue
        sites = list(dict.fromkeys([*writes[name].values(), *reads[name].values()]))
        if len(sites) <= 16:
            hints[name] = sites
        if len(hints) == 48:
            break
    return hints


def read(root, graph, area):
    paths = {n["path"] for n in graph["nodes"] if n["kind"] == "file"}
    if area:
        scope = next((m for m in graph["overview"]["modules"] if m["id"] == area), None)
        if not scope:
            raise DesktopError("分析区域已变更，请刷新地图。", 409)
        paths.intersection_update(scope["files"])
    sources = {}
    for path in sorted(paths):
        value, _ = snapshot(root, path, limit=MAP_FILE_LIMIT)
        if value is None:
            raise DesktopError("源码已变化，请刷新工作区。", 409)
        if value.strip():
            sources[path] = value.splitlines()
    if not sources:
        raise DesktopError("当前范围没有可供项目模型分析的源码。", 422)
    return sources


def anchors(graph):
    """Use both sides of known references as reading hints, never as business edges."""
    weights = defaultdict(dict)
    nodes = {n.get("id", n["path"]): n for n in graph["nodes"]}

    def mark(path, line, weight):
        weights[path][line] = max(weight, weights[path].get(line, 0))

    for node in nodes.values():
        if node["kind"] != "file":
            mark(node["path"], node["line"], 4)
    for edge in graph.get("edges", []):
        if edge["kind"] in {"定义", "导入"}:
            continue
        dest = nodes[edge["target"]]
        mark(edge["path"], edge["line"], 10)
        if dest["kind"] != "file":
            mark(dest["path"], dest["line"], 7)
    return weights


# Language-independent signals for choosing snippets. No task or relationship
# is inferred here. A dynamic call does not need a matching static graph edge.
CALL = re.compile(r"[\w)]\s*\(")
CONTROL = re.compile(
    r"\b(?:if|else|case|return|await|yield|throw|catch|except|when|match|async|def|fn|func|function)\b"
)
PATH = re.compile(r"""['"\x60]/[\w{:$]""")
BIND = re.compile(r"[\w.]+\s*=\s*[{(\w]|\w+\.\w+\s*[=(]|=>|:\s*\w+\.|&&|\|\|")
BOILERPLATE = re.compile(
    r"^(?:import\b|from\b|package\b|using\b|#include|//|/\*|\*\s|export default \w+;?$)"
)
AUXILIARY = re.compile(
    r"(?:^|[/._-])(?:styles?|tests?|spec|__tests__|fixtures?|mocks?|generated|vendor)(?:[/._-]|$)",
    re.I,
)


def ranked(path, lines, locations):
    """Prioritize real operations and their nearby inputs/results, then context."""
    weight = {}
    for i, raw in enumerate(lines, 1):
        line = raw.strip()[:SNIPPET_CHARS]
        if not line or not any(c.isalnum() for c in line):
            continue
        score = locations.get(i, 0)
        if not BOILERPLATE.match(line):
            score += 3 * bool(CALL.search(line)) + 3 * bool(CONTROL.search(line))
            score += 6 * bool(PATH.search(line)) + 3 * bool(BIND.search(line))
        else:
            score -= 3
        if len(line) > 400:
            score -= 10
        weight[i] = score
    support = bool(
        AUXILIARY.search(path)
        or PurePosixPath(path).suffix in {".css", ".scss", ".less"}
    )

    def priority(i):
        context = max((weight.get(i + j, 0) for j in (-2, -1, 1, 2)), default=0)
        return weight[i] + min(4, context // 2) - 6 * support

    # Limit how much memory a generated file with many tiny lines can claim.
    candidates = heapq.nlargest(4096, ((priority(i), -i) for i in weight))
    weight.clear()
    for rank, (score, neg_i) in enumerate(candidates):
        # Share the first few places across files. Remaining space goes to
        # useful lines irrespective of file size or position in the directory.
        yield (max(0, 3 - rank), score, -rank), -neg_i


def select(sources, graph):
    weights = anchors(graph)
    chosen = defaultdict(set)
    queue = []
    for path, lines in sources.items():
        it = ranked(path, lines, weights.get(path, {}))
        item = next(it, None)
        if item:
            score, n = item
            heapq.heappush(queue, (tuple(-s for s in score), path, n, it))
    # The total size of the ID prefixes is independent of assignment order.
    # Each encoded row's quotes also account for the escaped newline between
    # rows. Each file adds a key, a colon and a comma (except the first one).
    budget = PACKET_BYTES - 1
    count = 0
    while queue and budget >= 5 + len(str(count + 1)):
        _, path, n, it = heapq.heappop(queue)
        line = sources[path][n - 1].strip()[:SNIPPET_CHARS]
        cost = size(f"E{count + 1} {line}")
        if path not in chosen:
            cost += size(path) + 2
        if cost <= budget:
            chosen[path].add(n)
            count += 1
            budget -= cost
        item = next(it, None)
        if item:
            score, n = item
            heapq.heappush(queue, (tuple(-s for s in score), path, n, it))
    return chosen


def pack(sources, selected=None):
    packet, refs, coverage = {}, {}, {}
    # Count the opening brace. The final key's comma stands for the closing brace.
    total = 1
    for path, lines in sources.items():
        rows = []
        first = None
        complete = True
        if selected is not None and path not in selected:
            continue
        for n, raw in enumerate(lines, 1):
            if not raw.strip():
                continue
            if selected is not None and n not in selected[path]:
                complete = False
                continue
            value = raw.rstrip()
            if selected is not None:
                if len(value.strip()) > SNIPPET_CHARS:
                    complete = False
                value = value.strip()[:SNIPPET_CHARS]
            ref = f"E{len(refs) + 1}"
            row = ref + " " + value
            total += size(row)
            if total > PACKET_BYTES:
                return None
            refs[ref] = {"path": path, "line": n}
            if first is None:
                first = n
            rows.append(row)
        if rows:
            total += size(path) + 2
            if total > PACKET_BYTES:
                return None
            packet[path] = "\n".join(rows)
            coverage[path] = dict(lines=len(rows), complete=complete, first=first)
    return packet, refs, coverage


def prepare(root, graph, area):
    agent_progress.note("核对源码索引和可引用行号")
    sources = read(root, graph, area)
    result = pack(sources)
    sampled = result is None
    if sampled:
        agent_progress.note("在本地选取各文件的操作、调用和结果处理代码")
        result = pack(sources, select(sources, graph))
    if not result or not result[0]:
        raise DesktopError("当前选区未提取到有效源码。", 422)
    packet, refs, coverage = result
    reading = dict(
        sampled=sampled,
        available=len(sources),
        lines=len(refs),
        available_lines=sum(
            bool(line.strip()) for lines in sources.values() for line in lines
        ),
        complete_files=sum(c["complete"] for c in coverage.values()),
        by_file=coverage,
        bytes=size(packet),
    )
    return packet, refs, reading
