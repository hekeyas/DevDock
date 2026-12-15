"""Pair two complete task reports offline and render both traces in one HTML file."""

import argparse
import json
from pathlib import Path

from evals.tasks import save, summarize


def pair(before, after):
    if not before.get("live") or not after.get("live"):
        raise ValueError("架构对照需要两份真实模型报告")
    if any(before.get(key) != after.get(key) for key in ("model", "effort")):
        raise ValueError("两组模型或推理强度不一致")

    def index(report):
        rows = report["runs"]
        keys = {(r["id"], r["retrieval"], r["question"]): r for r in rows}
        if not keys or len(keys) != len(rows) or len(rows) != report["expected"]:
            raise ValueError("任务有重复或报告未完成")
        return keys

    old, new = index(before), index(after)
    if old.keys() != new.keys():
        raise ValueError("任务、题面或检索配置不一致")
    baseline = [old[k] for k in new]
    return {
        **after,
        "summary": summarize(after["runs"]),
        "baseline": {
            "engine": before.get("engine"),
            "runs": baseline,
            "summary": summarize(baseline),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--html", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    options = parser.parse_args()
    try:
        report = pair(
            json.loads(options.before.read_text(encoding="utf-8")),
            json.loads(options.after.read_text(encoding="utf-8")),
        )
    except (KeyError, ValueError, OSError) as e:
        parser.error(str(e))
    save(report, options)


if __name__ == "__main__":
    main()
