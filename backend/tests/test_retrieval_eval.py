"""The evaluation never requires a model account or a downloaded checkout."""

import json
import re
import unittest

from evals import retrieval


class EvaluationTests(unittest.TestCase):
    def test_missing_targets_count_as_zero(self):
        def row(rank, ms):
            return {
                "rank": dict.fromkeys(["prior", "bm25", "equal", "hybrid"], rank),
                "snippet": rank == 1,
                "ms": ms,
            }

        report = retrieval.summarize(
            [
                {
                    "cases": [row(None, 2), row(1, 1), row(2, 6)],
                    "absent": [{"results": 3}, {"results": 0}],
                }
            ]
        )
        self.assertEqual(report["methods"]["hybrid"], dict(hit1=1, hit5=2, mrr5=0.5))
        self.assertEqual(report["snippet5"], 1)
        self.assertEqual(report["abstained"], 1)
        self.assertEqual((report["p50_ms"], report["p95_ms"]), (2, 6))

    def test_report_roundtrips_code_markers_as_data(self):
        runs = [{"marker": "</script><div>还原代码</div>"}]
        html = retrieval.html_report(runs, {})
        block = re.search(r'<script id="data".*?>(.*?)</script>', html, re.S)
        self.assertNotIn("<div>", block[1])
        self.assertEqual(json.loads(block[1])["runs"], runs)

    def test_all_suites_are_pinned_with_distinct_questions(self):
        seen = set()
        for name in retrieval.SUITES:
            data = json.loads((retrieval.HERE / f"{name}.json").read_text())
            self.assertRegex(data["commit"], r"^[0-9a-f]{40}$")
            for query, target, marker in data["cases"]:
                self.assertNotIn(query, seen)
                self.assertTrue(target and marker)
                seen.add(query)
