"""Bounded, local source retrieval for project conversations and offline evaluation."""

import hashlib
import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import PurePosixPath
from time import perf_counter

from app.services.agent_files import eligible, snapshot
from app.services.errors import DesktopError
from app.services.project_map import MAP_FILE_LIMIT

TOP_K = 5
WINDOW = 24
MAX_SNIPPET = 800
RADIUS = 9
MAX_CALLS = 3
WORDS = re.compile(r"[a-zA-Z][a-zA-Z0-9]*|[\u3400-\u9fff]+")
BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
STOP = set(
    "how where why when which who does did can and are was what for from to in is the "
    "do of an or at by with it we user my that this just have should would show me "
    "find has as if on be there its please".split()
) | set(
    "哪里 里是 如何 为什么 什么 一下 哪个 哪些 可以 能否 代码 文件 项目 功能 这个 怎么 怎样 我的 在哪 帮我 找到 里的 是否 处理".split()
)


def tokens(text):
    """Keep whole identifiers and camel/snake components. Chinese uses bigrams."""
    for match in WORDS.finditer(text):
        value = match[0]
        if not value.isascii():
            for i in range(len(value) - 1):
                yield value[i : i + 2]
        elif 1 < len(value) <= 100:
            yield value.casefold()
            parts = BOUNDARY.split(value)
            if len(parts) > 1:
                yield from (p.casefold() for p in parts if len(p) > 1)


def keywords(query):
    return list(dict.fromkeys(t for t in tokens(query[:500]) if t not in STOP))[:48]


def fingerprint(text):
    return hashlib.sha256(text.encode()).digest()


class SourceIndex:
    """Postings only. Keep snippets out of the shared cache and recheck before use."""

    def __init__(self, root, paths):
        self.digests = {}
        self.postings = defaultdict(list)
        self.windows = []
        total = 0
        for path in paths:
            try:
                text, _ = snapshot(root, path, limit=MAP_FILE_LIMIT)
            except DesktopError:
                continue
            if not text:
                continue
            lines = text.splitlines()
            self.digests[path] = fingerprint(text)
            name = PurePosixPath(path)
            names = list(tokens(name.stem)) * 2 + list(tokens(str(name.parent)))
            for start in range(0, len(lines), WINDOW):
                bag = Counter(
                    tokens(
                        "\n".join(row[:800] for row in lines[start : start + WINDOW])
                    )
                )
                if not bag:
                    continue
                bag.update(names)
                index = len(self.windows)
                size = sum(bag.values())
                total += size
                self.windows.append((path, start, size))
                for token, count in bag.items():
                    self.postings[token].append((index, count))
        self.avg = total / max(1, len(self.windows))

    def rank(self, words):
        # BM25 over source windows. Each file competes with its strongest window.
        scores = Counter()
        idfs = {}
        for word in words:
            postings = self.postings.get(word)
            if not postings:
                continue
            idf = math.log(
                1 + (len(self.windows) - len(postings) + 0.5) / (len(postings) + 0.5)
            )
            idfs[word] = idf
            for index, count in postings:
                size = self.windows[index][2]
                scores[index] += (
                    idf * count * 2.2 / (count + 1.2 * (0.25 + 0.75 * size / self.avg))
                )
        best = {}
        for index, score in scores.items():
            path, start, _ = self.windows[index]
            if path not in best or score > best[path][0]:
                best[path] = (score, start)
        return (
            sorted(best, key=lambda p: (-best[p][0], p)),
            {p: x[1] for p, x in best.items()},
            idfs,
        )


@lru_cache(maxsize=2)
def _cached(root, version, paths):
    # Graph version is a content digest. The paths also bind the Git visibility set.
    return SourceIndex(root, paths)


def graph_ranks(view, active_file, paths):
    """Keep real feature matches separate from the map's default overview."""
    direct = {}
    neighbors = {}
    if active_file in paths:
        direct[active_file] = (1, "当前文件")
    static = view["source"] == "静态线索"
    if not view["fallback"]:
        for item in view["tasks"]:
            for i, path in enumerate(item["files"]):
                if path in paths:
                    direct.setdefault(
                        path, (item.get("line") if i == 0 else None, view["source"])
                    )
        for link in view["links"]:
            for ref in link["evidence"]:
                if ref["path"] in paths:
                    direct.setdefault(
                        ref["path"], (ref["line"], "静态关联" if static else "功能关联")
                    )
    for symbol in view["symbols"]:
        if symbol["path"] in paths:
            direct.setdefault(symbol["path"], (symbol["line"], "符号匹配"))
    for ref in view["references"]:
        path = ref["path"]
        if path in paths and ref["from"] in direct and path not in direct:
            reason = ("推断" if ref["inferred"] else "") + ref["kind"]
            neighbors.setdefault(path, (ref["line"], reason))
    return direct, neighbors


def fuse(lexical, direct, neighbors, *, weights, equal):
    """Weighted reciprocal rank fusion. A one-hop hint alone has lower priority."""
    scores = Counter()
    for i, path in enumerate(lexical, 1):
        scores[path] += 1 / (8 + i)
    for i, path in enumerate(direct, 1):
        weight = 1 if equal else weights.get(path, 0.08)
        scores[path] += weight / (8 + i)
    for i, path in enumerate(neighbors, 1):
        scores[path] += (0.35 if equal else 0.04) / (8 + i)
    return sorted(scores, key=lambda p: (-scores[p], p))


def excerpt(lines, center):
    start, end = max(0, center - RADIUS), min(len(lines), center + RADIUS + 1)
    # Always include the matching line, even in files with very long lines.
    while end - start > 1 and sum(len(s) + 1 for s in lines[start:end]) > MAX_SNIPPET:
        if center - start >= end - 1 - center:
            start += 1
        else:
            end -= 1
    text = "\n".join(lines[start:end])
    if len(text) > MAX_SNIPPET:
        text = text[: MAX_SNIPPET - 1] + "…"
    return {"line": center + 1, "start": start + 1, "end": end, "snippet": text}


class Retrieval:
    def __init__(self, root, graph, inventory):
        self.root = root
        self.graph = graph
        files = {n["path"] for n in graph.nodes.values() if n["kind"] == "file"}
        self.paths = tuple(
            sorted(p for p in files.intersection(inventory) if eligible(p))
        )
        self.indexed = 0
        self.history = []
        self.refs = {}

    def retrieve(self, query, *, view=None, active_file=None, drafts=(), mode="hybrid"):
        if len(self.history) >= MAX_CALLS:
            raise DesktopError(
                "本轮定位次数已用完，可继续用 search 或 read_file 核对。", 422
            )
        start = perf_counter()
        if view is None:
            view = self.graph.lookup(query)
        index = _cached(self.root, self.graph.version, self.paths)
        self.indexed = len(index.digests)
        words = keywords(query)
        lexical, windows, idfs = index.rank(words)
        direct, adjacent = graph_ranks(view, active_file, index.digests)
        # A user selection should outrank inferred neighbors. Edited features
        # and model drafts are useful hints, but can overlap on generic words.
        weights = {active_file: 1.25}
        if not view["stale"] and not view["fallback"]:
            for item in view["tasks"]:
                if item["id"] == self.graph.focus:
                    weights.update(dict.fromkeys(item["files"], 1.25))
            if view["revision"]:
                for path, (_, signal) in direct.items():
                    if signal != "符号匹配":
                        weights.setdefault(
                            path, 0.55 if view["source"] == "用户图谱" else 0.30
                        )
        if mode == "bm25":
            direct, adjacent = {}, {}
        # One common component of an otherwise absent compound identifier is
        # weak evidence. Do not fill the prompt on the strength of that word.
        if (
            len(idfs) == 1
            and len(words) >= 3
            and query.isascii()
            and WORDS.fullmatch(query.strip())
        ):
            lexical = []
        order = fuse(lexical, direct, adjacent, weights=weights, equal=mode == "equal")
        hits = []
        limit = TOP_K if not self.history else 3
        for path in order[: TOP_K * 3]:
            if path in drafts:
                continue
            try:
                raw, _ = snapshot(self.root, path, limit=MAP_FILE_LIMIT)
            except DesktopError:
                continue
            if not raw or fingerprint(raw) != index.digests[path]:
                continue
            lines = raw.splitlines()
            line, signal = direct.get(path, adjacent.get(path, (None, None)))
            reasons = [signal] if signal else []
            center = max(0, (line or 1) - 1)
            if path in windows:
                offset = windows[path]

                def score(i):
                    terms = set(tokens(lines[i][:800]))
                    return sum(idfs.get(t, 0) for t in words if t in terms)

                # Prefer a keyword surrounded by other matches over an isolated mention.
                span = range(offset, min(offset + WINDOW, len(lines)))
                scores = {i: score(i) for i in span}
                pick = max(
                    span,
                    key=lambda i: (
                        scores[i]
                        + (0.25 if scores[i] else 0)
                        * sum(scores.get(j, 0) for j in range(i - 2, i + 3))
                    ),
                )
                if scores[pick] > 0:
                    center = pick
                    reasons.append("源码匹配")
                else:
                    reasons.append("路径匹配")
            if center >= len(lines):
                continue
            key = (path, center)
            snippet = excerpt(lines, center)
            content = snippet.pop("snippet")
            meta = self.refs.setdefault(
                key,
                {
                    "id": f"E{len(self.refs) + 1}",
                    "path": path,
                    "signals": reasons,
                    **snippet,
                },
            )
            hits.append({**meta, "snippet": content})
            if len(hits) == limit:
                break
        self.history.append(round((perf_counter() - start) * 1000, 1))
        return hits

    def report(self, citations=()):
        cited = (
            {x for x in citations if isinstance(x, str)}
            if isinstance(citations, list)
            else set()
        )
        return {
            "version": self.graph.version,
            "files": self.indexed,
            "ms": round(sum(self.history), 1),
            "rounds": len(self.history),
            "hits": [{**r, "cited": r["id"] in cited} for r in self.refs.values()],
        }
