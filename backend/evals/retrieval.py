"""Offline, fixed-revision benchmark for the first retrieval before any model calls."""

import argparse
import io
import json
import math
import subprocess
import tarfile
import tempfile
from pathlib import Path
from time import perf_counter

from app.services import local_git, project_agent, project_map
from app.services.agent_graph import TaskMap
from app.services.agent_retrieval import TOP_K, Retrieval

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORE = ("devdock", "jira", "realworld")
SUITES = (*CORE, "deerflow")


def export_checkout(repo, commit, folder):
    """Export tracked inputs, never run the selected project's own code."""
    if not repo.is_dir():
        raise SystemExit(f"缺少本地仓库 {repo}，请参照 docs/retrieval.md 准备样本。")
    try:
        archive = subprocess.check_output(
            local_git.git_args("-C", str(repo), "archive", "--format=tar", commit),
            env=local_git.git_env(),
            stderr=subprocess.PIPE,
            timeout=60,
        )
    except subprocess.CalledProcessError:
        raise SystemExit(f"找不到 {repo} 的评测提交 {commit}。") from None
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(
            folder, members=(entry for entry in tar if entry.isfile()), filter="data"
        )
    local_git.run_git(folder, "init", "-q")


def run_suite(name, repos):
    data = json.loads((HERE / f"{name}.json").read_text())
    repo = ROOT if name == "devdock" else repos / data["repo"]
    if name == "deerflow" and not repo.is_dir() and repos == ROOT / "repositories":
        repo = ROOT.parent / "deer-flow"
    tree = data["commit"] + (":" + data["subdir"] if data.get("subdir") else "")
    with tempfile.TemporaryDirectory(prefix="devdock-eval-") as tmp:
        folder = Path(tmp).resolve()
        export_checkout(repo, tree, folder)
        start = perf_counter()
        graph = project_map.build(folder)
        if graph.get("warnings"):
            raise SystemExit(f"源码索引不完整：{graph['warnings']}")
        task_map = TaskMap(graph)
        paths = project_agent.inventory_paths(folder)
        map_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        cold = Retrieval(folder, task_map, paths)
        cold.retrieve("warmup")
        first_ms = (perf_counter() - start) * 1000
        cases = []
        for query, target, marker in data["cases"]:
            content = (folder / target).read_text() if target in cold.paths else ""
            if not marker or marker not in content:
                raise ValueError(f"标注不匹配：{target} / {marker}")
            started = perf_counter()
            view = task_map.lookup(query, initial=True)
            hits = Retrieval(folder, task_map, paths).retrieve(query, view=view)
            elapsed = (perf_counter() - started) * 1000
            lexical = Retrieval(folder, task_map, paths).retrieve(
                query, view=view, mode="bm25"
            )
            equal = Retrieval(folder, task_map, paths).retrieve(
                query, view=view, mode="equal"
            )
            prior = paths.copy()
            project_agent.order_paths(prior, query, None, view)
            rank = {}
            for method, items in (
                ("prior", prior[:TOP_K]),
                ("bm25", [h["path"] for h in lexical]),
                ("equal", [h["path"] for h in equal]),
                ("hybrid", [h["path"] for h in hits]),
            ):
                rank[method] = items.index(target) + 1 if target in items else None
            cases.append(
                {
                    "query": query,
                    "target": target,
                    "marker": marker,
                    "line": content.count("\n", 0, content.index(marker)) + 1,
                    "rank": rank,
                    "snippet": any(
                        h["path"] == target and marker in h["snippet"] for h in hits
                    ),
                    "ms": round(elapsed, 2),
                    "candidates": [f"{h['path']}:{h['line']}" for h in hits],
                }
            )
        absent = []
        for query in data["absent"]:
            view = task_map.lookup(query, initial=True)
            result = Retrieval(folder, task_map, paths).retrieve(query, view=view)
            absent.append({"query": query, "results": len(result)})
        return dict(
            repo=data["repo"],
            split="development" if name in CORE else "holdout",
            commit=data["commit"],
            version=graph["version"],
            subdir=data.get("subdir", ""),
            files=cold.indexed,
            map_ms=round(map_ms, 1),
            first_ms=round(first_ms, 1),
            cases=cases,
            absent=absent,
        )


def summarize(runs):
    rows = [row for run in runs for row in run["cases"]]
    negatives = [row for run in runs for row in run["absent"]]
    n = len(rows)
    result = {"questions": n, "methods": {}}
    for method in ("prior", "bm25", "equal", "hybrid"):
        ranks = [row["rank"][method] for row in rows if row["rank"][method]]
        result["methods"][method] = {
            "hit1": ranks.count(1),
            "hit5": len(ranks),
            "mrr5": round(sum(1 / r for r in ranks) / n, 4),
        }
    timings = sorted(row["ms"] for row in rows)
    result.update(
        snippet5=sum(r["snippet"] for r in rows),
        absent=len(negatives),
        abstained=sum(row["results"] == 0 for row in negatives),
        p50_ms=timings[math.ceil(n * 0.50) - 1],
        p95_ms=timings[math.ceil(n * 0.95) - 1],
    )
    return result


def html_report(runs, summary):
    # Keep local paths, raw snippets and template-breaking text out of the report.
    payload = json.dumps({"runs": runs, "summary": summary}, ensure_ascii=False)
    template = (HERE / "report.html").read_text(encoding="utf-8")
    return template.replace("<!-- evaluation -->", payload.replace("<", r"\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=(*SUITES, "core", "all"), default="devdock")
    parser.add_argument("--repos", type=Path, default=ROOT / "repositories")
    parser.add_argument("--html", type=Path, help="输出可离线查看的逐题报告")
    parser.add_argument("--json", action="store_true", help="逐题输出结果和候选位置")
    parser.add_argument(
        "--min-hits", type=int, help="未达到指定命中题数时以非零状态退出"
    )
    options = parser.parse_args()
    selection = {"all": SUITES, "core": CORE}.get(options.suite, [options.suite])
    runs = [run_suite(s, options.repos) for s in selection]
    summary = summarize(runs)
    if options.html:
        options.html.write_text(html_report(runs, summary), encoding="utf-8")
    if options.json:
        print(
            json.dumps(dict(summary=summary, runs=runs), ensure_ascii=False, indent=2)
        )
    else:
        for run in runs:
            path = "/".join(filter(None, [run["repo"], run["subdir"]]))
            print(
                f"{path} @ {run['commit'][:8]} · {run['files']} files · "
                f"map {run['map_ms']} ms · first query {run['first_ms']} ms"
            )
        print("method   Hit@1  Hit@5  MRR@5")
        for label, scores in summary["methods"].items():
            print(
                f"{label:8} {scores['hit1']:>2}/{summary['questions']} {scores['hit5']:>2}/{summary['questions']}  {scores['mrr5']:.4f}"
            )
        print(
            f"snippet@5 {summary['snippet5']}/{summary['questions']} · no hit on unrelated queries {summary['abstained']}/{summary['absent']}"
        )
        print(f"hybrid warm p50 {summary['p50_ms']} ms · p95 {summary['p95_ms']} ms")
    if (
        options.min_hits is not None
        and summary["methods"]["hybrid"]["hit5"] < options.min_hits
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
