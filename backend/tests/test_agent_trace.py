"""Timing, usage and task evaluation contract tests."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.services import (
    agent_model,
    agent_progress,
    agent_sandbox,
    agent_settings,
    agent_trace,
    native_codex,
)
from app.services.agent_tools import Tool, Toolset
from app.services.errors import DesktopError
from evals import compare, tasks


class TraceTests(unittest.TestCase):
    def test_timing_and_unreported_usage(self):
        with patch.object(agent_trace, "monotonic", return_value=10) as clock:
            with agent_trace.capture() as log:
                with agent_trace.span("model", "generate") as fields:
                    clock.return_value = 10.5
                    fields["usage"] = {
                        "prompt_tokens": 13,
                        "completion_tokens": 3,
                        "private": "discard",
                    }
                with agent_trace.span("tool", "run") as step:
                    with log.waiting():
                        clock.return_value = 11
                        state = log.snapshot()
                        self.assertEqual(state["wait_ms"], 500)
                        self.assertEqual(state["steps"][-1]["state"], "waiting")
                    clock.return_value = 11.125
                    step.update(ok=False, exit_code=1)
                with agent_trace.span("model", "generate"):
                    clock.return_value = 11.75
            clock.return_value = 100
            result = log.snapshot()
        self.assertEqual(result["elapsed_ms"], 1750)
        self.assertEqual(result["model_ms"], 1125)
        self.assertEqual(result["tool_ms"], 125)
        self.assertEqual(result["wait_ms"], 500)
        self.assertEqual(result["requests"], 2)
        self.assertEqual(result["metered"], 1)
        self.assertEqual(result["input_tokens"], 13)
        self.assertEqual(result["steps"][1]["exit"], 1)
        self.assertEqual(result["steps"][1]["state"], "error")
        self.assertNotIn("private", str(result))
        self.assertIsNone(agent_trace.current())

    def test_delegated_tool_does_not_double_count_child_intervals(self):
        with patch.object(agent_trace, "monotonic", return_value=1) as clock:
            with agent_trace.capture() as log:
                with agent_trace.span("tool", "task"):
                    clock.return_value = 1.2
                    with agent_trace.span("model", "generate"):
                        clock.return_value = 2
                    with agent_trace.span("tool", "read_file"):
                        clock.return_value = 2.1
            data = log.snapshot()
        self.assertEqual(data["tools"], 2)
        self.assertEqual(data["elapsed_ms"], 1100)
        self.assertEqual(data["model_ms"], 800)
        self.assertEqual(data["tool_ms"], 300)

    def test_progress_snapshot_and_error_do_not_store_contents(self):
        key = str(uuid4())

        def deny(_):
            raise DesktopError("internal error", 403)

        tools = Toolset(
            {"edit": Tool("", lambda _: "private content"), "run": Tool("", deny)}
        )
        with self.assertRaises(ValueError):
            with agent_progress.track(key):
                tools.dispatch("edit", "private argument")
                snap = agent_progress.status(key)
                tools.dispatch("run", "private command")
                raise ValueError
        self.assertEqual(snap["trace"]["tools"], 1)
        saved = agent_progress.status(key)
        self.assertEqual(saved["state"], "failed")
        self.assertEqual(saved["trace"]["steps"][-1]["reason"], "denied")
        self.assertIsNone(saved["trace"]["input_tokens"])
        self.assertNotIn("private", json.dumps(saved["trace"]))
        self.assertNotIn("internal error", json.dumps(saved))
        self.assertNotIn("_trace", saved)

    def test_malformed_or_missing_counts_are_not_zero(self):
        for u in (
            None,
            {},
            {"input_tokens": 0},
            {"input_tokens": -2, "output_tokens": 1},
            {"input_tokens": "4", "output_tokens": 5},
            {"input_tokens": True, "output_tokens": 1},
        ):
            self.assertIsNone(agent_trace.token_counts(u))
        self.assertEqual(
            agent_trace.token_counts(dict(input_tokens=0, output_tokens=0)),
            dict(input_tokens=0, output_tokens=0),
        )

    def test_cli_counts_only_incremental_usage_including_cached_input_once(self):
        server = SimpleNamespace(total=(0, 0))
        tick = {"total": dict(inputTokens=100, outputTokens=2, cachedInputTokens=80)}
        self.assertEqual(
            native_codex._usage(server, tick), dict(input_tokens=100, output_tokens=2)
        )
        self.assertIsNone(native_codex._usage(server, tick))
        tick["total"].update(inputTokens=145, outputTokens=7)
        self.assertEqual(
            native_codex._usage(server, tick), dict(input_tokens=45, output_tokens=5)
        )
        self.assertIsNone(native_codex._usage(server, {}))

    def test_compatible_api_usage(self):
        data = {
            "choices": [{"message": {"content": '{"reply":"done"}'}}],
            "usage": dict(prompt_tokens=20, completion_tokens=5),
        }
        usage = {}
        with patch.object(agent_model, "provider_json", return_value=data):
            agent_model._api(
                "question", {}, agent_settings.AgentOptions(), None, usage=usage
            )
        self.assertEqual(usage, dict(input_tokens=20, output_tokens=5))


class TaskEvaluationTests(unittest.TestCase):
    @unittest.skipUnless(agent_sandbox.backend(), "OS command isolation required")
    def test_offline_tasks_exercise_tools_and_approval(self):
        with patch.object(tasks.model_catalog, "read", side_effect=AssertionError):
            rows = [
                tasks.run_case(c, agent_settings.Connection(), False, True)
                for c in tasks.CASES
            ]
        self.assertEqual(
            tasks.summarize(rows)["passed"],
            4,
            [(r["checks"], r["error"]) for r in rows],
        )
        self.assertEqual(rows[2]["exits"], [1, 0])
        self.assertEqual(rows[-1]["decisions"], ["deny"])
        self.assertEqual(rows[-1]["exits"], [])
        self.assertFalse(tasks.summarize(rows)["requests"])
        self.assertIsNone(tasks.summarize(rows)["tokens"])

    def test_unchanged_scope_and_hidden_assertion_required(self):
        from dataclasses import replace

        case = replace(tasks.CASES[1], acceptance="raise AssertionError('hidden')\n")
        if not agent_sandbox.backend():
            self.skipTest("OS command isolation required")
        row = tasks.run_case(case, agent_settings.Connection(), False, False)
        self.assertEqual(row["exits"], [0])
        self.assertFalse(row["passed"])
        self.assertFalse(row["checks"]["独立验收通过"])
        self.assertNotIn("hidden", str(row))
        self.assertEqual(tasks.summarize([row])["failures"], {"独立验收通过": 1})

    def test_compare_pairs_by_task_and_retrieval_and_rejects_mixed_runs(self):
        runs = [
            dict(
                id="a",
                question="q",
                retrieval=enabled,
                passed=True,
                trace=None,
                ms=20,
                error=None,
                checks={"ok": True},
            )
            for enabled in (True, False)
        ]
        old = dict(live=True, model="fixture", effort="medium", runs=runs, expected=2)
        new = {**old, "runs": runs[::-1]}
        result = compare.pair(old, new)
        self.assertEqual(result["baseline"]["runs"], runs[::-1])
        self.assertIsNone(result["baseline"]["summary"]["tokens"])
        for change in [
            dict(model="other"),
            dict(effort="low"),
            dict(live=False),
            dict(runs=runs[:1]),
            dict(runs=[runs[0]] * 2),
            dict(runs=[runs[0], dict(runs[1], question="different")]),
        ]:
            with self.assertRaises(ValueError):
                compare.pair(old, {**new, **change})

    def test_local_report_escapes_markup(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            opts = SimpleNamespace(json=out / "report.json", html=out / "report.html")
            data = {"question": "</script><div>task</div>"}
            tasks.save(data, opts)
            self.assertEqual(json.loads(opts.json.read_text()), data)
            self.assertNotIn(data["question"], opts.html.read_text())
            self.assertIn(r"\u003c/script>", opts.html.read_text())
