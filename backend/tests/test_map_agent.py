import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.services import map_agent, map_evidence, map_review, page_skills
from app.services.agent_settings import AgentOptions, Connection
from app.services.errors import DesktopError
from app.services.project_preferences import ProjectPreferences


def note(ref="E1", title="归档"):
    return dict(code=title, title=title, text="归档记录", evidence=ref)


def answer(ref="E1"):
    return dict(
        purpose=note(ref),
        areas=[dict(note(ref), members=[])],
        connections=[],
        flow=["归档"],
    )


class MapAgentTest(unittest.TestCase):
    def test_generation_preserves_explicit_preferences_and_other_calls(self):
        default = Connection()
        generated = map_agent.generation_connection(default)
        self.assertEqual(generated.options("project").effort, "low")
        self.assertIsNone(default.options("project").effort)
        for explicit in (
            Connection(effort="high"),
            Connection(project=AgentOptions(effort="medium")),
            Connection(model="chosen-model"),
            Connection(project=AgentOptions(model="chosen-model")),
            Connection(provider="api", base_url="https://example.org", model="example"),
        ):
            self.assertIs(map_agent.generation_connection(explicit), explicit)

    def test_only_the_matching_model_report_supplies_tasks_and_links(self):
        clues = {"items": [{"title": "Error"}], "links": []}
        index = {"source_clues": clues}
        report = dict(
            areas=[dict(id="a"), dict(id="b")],
            purpose=note(),
            connections=[dict(source="a", target="b")],
            flow=[note()],
        )
        loaded = map_agent.with_features(index, report)
        self.assertIs(loaded["source_clues"], clues)
        self.assertEqual(loaded["features"]["items"], report["areas"])
        self.assertEqual(loaded["features"]["links"], report["connections"])
        self.assertFalse(map_agent.with_features(index, None)["features"]["items"])
        self.assertNotIn("features", index)

    def analyze(self, sources, invoke, prior=None, quick=False):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for p, value in sources.items():
                (root / p).parent.mkdir(parents=True, exist_ok=True)
                (root / p).write_text(value)
            (root / ".env").write_text("never-indexed")
            graph = dict(
                nodes=[dict(id=p, kind="file", path=p) for p in sources],
                version="v1",
                edges=[],
                overview={
                    "entries": [],
                    "modules": [
                        dict(
                            id="src",
                            label="src",
                            category="代码模块",
                            files=list(sources),
                        )
                    ],
                },
                source_clues={
                    "items": [{"title": "untrusted-heuristic", "path": "main.py"}],
                    "links": [],
                },
            )
            with patch.object(map_agent.agent_model, "structured", side_effect=invoke):
                return map_agent.analyze(
                    root,
                    graph,
                    ProjectPreferences(),
                    object(),
                    page_skills.load("/local/1/map"),
                    prior=prior,
                    quick=quick,
                )

    def test_draft_reads_the_same_packet_but_requests_only_the_main_flow(self):
        sources = {"main.py": "create()\nshow()\n"}
        packets = []

        def model(prompt, schema, **kwargs):
            packets.append(json.loads(prompt.splitlines()[-1])[map_evidence.SOURCE_KEY])
            if len(packets) == 1:
                return answer()
            self.assertIn("功能草稿", prompt)
            return dict(
                purpose=note(),
                areas=["A 数据 录入 E1 录入数据", "B 数据 查看 E2 查看数据"],
                connections=["A B 1 2 提交 展示结果"],
                flow=["A", "B"],
            )

        detailed = self.analyze(sources, model)
        draft = self.analyze(sources, model, quick=True)
        self.assertEqual(packets[0], packets[1])
        self.assertTrue(draft["quick"])
        self.assertEqual(draft["reading"], detailed["reading"])
        self.assertEqual(draft["connections"][0]["description"], "展示结果")

    def test_reads_implementation_even_without_a_static_page_or_edge(self):
        sources = {f"modules/{i}/work.txt": "  code\n\n    save()" for i in range(40)}
        calls = []

        def model(prompt, schema, *, tools, role, **kwargs):
            self.assertIsNone(tools)
            self.assertEqual(role, "project")
            self.assertNotIn("never-indexed", prompt)
            self.assertNotIn("untrusted-heuristic", prompt)
            packet = json.loads(prompt.splitlines()[-1])[map_evidence.SOURCE_KEY]
            self.assertEqual(set(packet), set(sources))
            ref, _, code = packet["modules/39/work.txt"].splitlines()[1].partition(" ")
            self.assertEqual(code, "    save()")
            calls.append(prompt)
            return answer(ref)

        report = self.analyze(sources, model)
        self.assertEqual(len(calls), 1)
        self.assertEqual(report["purpose"]["line"], 3)
        self.assertEqual(report["areas"][0]["path"], "modules/39/work.txt")
        reading = report["reading"]
        self.assertFalse(reading["sampled"])
        self.assertEqual(reading["available"], reading["complete_files"])
        self.assertEqual(reading["available_lines"], 80)
        self.assertEqual(reading["lines"], 80)
        self.assertEqual(
            reading["by_file"]["modules/39/work.txt"],
            dict(lines=2, complete=True, first=1),
        )

    def test_short_codes_are_local_and_flow_reuses_verified_actions(self):
        proposal = dict(
            answer(),
            areas=[
                dict(note("E1", "添加商品"), code="A"),
                dict(note("E2", "提交订单"), code="B"),
            ],
            connections=[
                ["A", "B", "E1", "E2", "前置", "准备商品", "将选中商品加入订单"]
            ],
            flow=["A", "B"],
        )
        refs = {"E1": dict(path="cart", line=11), "E2": dict(path="order", line=12)}
        report = map_agent.verify(proposal, refs)
        self.assertEqual(
            [i["id"] for i in report["flow"]], [i["id"] for i in report["areas"]]
        )
        self.assertEqual([i["line"] for i in report["flow"]], [11, 12])
        self.assertEqual(report["connections"][0]["target"], report["areas"][1]["id"])
        self.assertEqual(
            map_agent.verify(dict(proposal, flow=["A", "X", "B"]), refs)["flow"], []
        )
        for key in ("title", "code"):
            first, second = proposal["areas"]
            with self.subTest(key=key), self.assertRaises(DesktopError):
                map_agent.verify(
                    dict(proposal, areas=[first, {**second, key: first[key]}]), refs
                )

    def test_unknown_evidence_or_no_tasks_rejected(self):
        for output in (
            answer("E404"),
            dict(answer(), areas=[]),
            dict(answer(), areas=[dict(note(), members=["E404"])]),
        ):
            with self.subTest(output=output), self.assertRaises(DesktopError):
                self.analyze({"a": "only one line"}, lambda *a, **k: output)

    def test_same_file_separate_tasks_and_reciprocal_connections(self):
        first, second = note("E1", "录入"), note("E2", "审核")
        edge = ["录入", "审核", "E1", "E2", "提交", "提交审核", "将记录交给审核员"]
        back = ["审核", "录入", "E2", "E1", "提交", "退回", "审核未通过时退回录入"]

        def model(*args, **kwargs):
            return dict(
                purpose=first,
                flow=["录入", "审核"],
                areas=[first, second],
                connections=[
                    edge,
                    back,
                    edge,
                    [*edge[:3], "E1", *edge[4:]],
                    ["录入", "未知", *edge[2:]],
                ],
            )

        report = self.analyze({"shared": "send()\nreturn_to_editor()"}, model)
        self.assertEqual(len(report["connections"]), 2)
        self.assertEqual(report["rejected"], 2)
        self.assertEqual(len(report["architecture"]["nodes"]), 3)
        self.assertEqual(
            [item["line"] for item in report["connections"][0]["evidence"]], [1, 2]
        )

    def test_large_repository_uses_one_call_with_bounded_verified_source(self):
        calls = []
        sources = {
            "a": "\n".join(
                "if updated: persist()" if n == 4210 else f"work {n}"
                for n in range(1, 5000)
            ),
            "b": "\nconfirm",
            "c": "display result",
        }

        def invoke(prompt, schema, *, tools, **kwargs):
            self.assertIsNone(tools)
            calls.append(prompt)
            packet = json.loads(prompt.splitlines()[-1])[map_evidence.SOURCE_KEY]
            self.assertEqual(set(packet), set(sources))
            self.assertLessEqual(map_evidence.size(packet), map_evidence.PACKET_BYTES)
            self.assertNotIn("never-indexed", prompt)
            row = next(r for r in packet["a"].splitlines() if "persist()" in r)
            ref = row.split()[0]
            self.assertEqual(schema["areas"]["items"], {"type": "string"})
            return dict(answer(ref), areas=[f"归档 文件 保存 {ref} 保存记录"])

        with patch.object(map_evidence, "PACKET_BYTES", 512):
            report = self.analyze(sources, invoke)
        self.assertEqual(len(calls), 1)
        self.assertTrue(report["reading"]["sampled"])
        self.assertEqual(report["files"], sorted(sources))
        self.assertEqual(report["reading"]["complete_files"], 2)
        self.assertEqual(report["reading"]["by_file"]["b"]["first"], 2)
        self.assertEqual(report["reading"]["available_lines"], 5001)
        self.assertFalse(report["reading"]["by_file"]["a"]["complete"])
        self.assertEqual(report["purpose"]["line"], 4210)

    def test_shared_budget_reaches_many_files_before_returning_to_large_ones(self):
        sources = {
            f"{i}/操作.txt": "import unrelated\n" * 100 + "if chosen: submit()"
            for i in range(60)
        }

        def model(prompt, *args, **kwargs):
            packet = json.loads(prompt.splitlines()[-1])[map_evidence.SOURCE_KEY]
            self.assertEqual(set(packet), set(sources))
            self.assertTrue(all("submit()" in code for code in packet.values()))
            self.assertLessEqual(map_evidence.size(packet), map_evidence.PACKET_BYTES)
            return dict(answer(), areas=["归档 文件 归档 E1 归档记录"])

        with patch.object(map_evidence, "PACKET_BYTES", 4096):
            report = self.analyze(sources, model)
        self.assertTrue(report["reading"]["sampled"])
        self.assertEqual(report["reading"]["complete_files"], 0)
        self.assertEqual(
            report["reading"]["lines"],
            sum(entry["lines"] for entry in report["reading"]["by_file"].values()),
        )

    def test_byte_limit_includes_escaped_text_keys_and_longer_ids(self):
        sources = {
            '目录/"A"': [f'  记录("{i}")' for i in range(1, 121)],
            "B": ["\tconfirm()"],
        }
        packet, _, _ = map_evidence.pack(sources)
        exact = map_evidence.size(packet)
        with patch.object(map_evidence, "PACKET_BYTES", exact):
            self.assertEqual(map_evidence.pack(sources)[0], packet)
        with patch.object(map_evidence, "PACKET_BYTES", exact - 1):
            self.assertIsNone(map_evidence.pack(sources))
        graph = {"nodes": [], "edges": []}
        with patch.object(map_evidence, "PACKET_BYTES", 2400):
            selected = map_evidence.select(sources, graph)
            packet, refs, _ = map_evidence.pack(sources, selected)
            self.assertGreaterEqual(len(refs), 100)
            self.assertLessEqual(map_evidence.size(packet), 2400)
            self.assertEqual(map_evidence.select(sources, graph), selected)

    def test_select_prioritizes_both_ends_of_calls_but_inference_cannot_reconcile(self):
        sources = {p: ["plain"] * 100 for p in ("a", "b")}
        graph = dict(
            nodes=[dict(id=p, path=p, kind="file") for p in sources]
            + [dict(id="b#save", path="b", kind="function", line=77)],
            edges=[
                dict(source="a", target="b#save", kind="调用", path="a", line=88),
            ],
        )
        with patch.object(map_evidence, "PACKET_BYTES", 35):
            self.assertEqual(
                map_evidence.select(sources, graph), {"a": {88}, "b": {77}}
            )
        self.assertEqual(map_agent.neighbors(graph), {"a": {"b"}, "b": {"a"}})
        graph["edges"][0]["inferred"] = True
        self.assertFalse(map_agent.neighbors(graph))

    def test_only_one_directly_supported_member_can_be_reconciled(self):
        refs = {
            f"E{i}": dict(path=p, line=i)
            for i, p in enumerate(["a", "b", "a2", "a3", "b2", "b"], 1)
        }

        def edge(
            ref="E3", target_ref="E2", target="审核", description="录入后交给审核员"
        ):
            return ["录入", target, ref, target_ref, "提交", "提交", description]

        proposal = dict(
            answer(),
            areas=[note("E1", "录入"), note("E2", "审核")],
            connections=[
                edge(),
                edge(ref="E4"),
                edge(target_ref="E5"),
                edge(ref="E6"),
                edge(ref="E99"),
                edge(target="录入"),
                edge(description=" "),
            ],
        )
        adjacent = {"a2": {"a"}, "a3": {"a2"}, "b2": {"b"}, "b": {"a"}}
        report = map_agent.verify(proposal, refs, adjacent)
        self.assertEqual([link["label"] for link in report["connections"]], ["提交"])
        self.assertEqual(report["areas"][0]["files"], ["a", "a2"])
        self.assertEqual(report["areas"][0]["members"], [refs["E3"]])
        self.assertEqual(report["reconciled"], 1)
        self.assertEqual(report["rejected"], 6)
        self.assertEqual(sum(report["rejection_reasons"].values()), 6)
        self.assertEqual(report["rejection_reasons"]["源码位置与功能归属不符"], 3)
        self.assertFalse(map_agent.verify(proposal, refs)["connections"])
        self.assertFalse(
            map_agent.verify(dict(proposal, connections=[]), refs, adjacent)[
                "connections"
            ]
        )

    def test_related_actions_and_parallel_effects_survive_api_and_projection(self):
        def model(prompt, schema, **kwargs):
            self.assertIn("group", schema["areas"]["items"]["properties"])
            first = [
                "调整金额",
                "查看汇总",
                "E1",
                "E3",
                "数据复用",
                "更新结果",
                "合计变化",
            ]
            return dict(
                answer(),
                areas=[
                    dict(note("E1", "调整金额"), group="收支"),
                    dict(note("E3", "查看汇总"), group="收支"),
                ],
                connections=[
                    first,
                    first,
                    [*first[:-1], "均值变化"],
                    [
                        "调整金额",
                        "查看汇总",
                        "E2",
                        "E4",
                        "数据复用",
                        "更新结果",
                        "合计变化",
                    ],
                    [
                        "查看汇总",
                        "调整金额",
                        "E4",
                        "E1",
                        "入口",
                        "编辑",
                        "可在汇总页编辑",
                    ],
                    first[:-1],
                ],
            )

        report = self.analyze({"ledger": "commit()\nupdate()\ntotal()\nopen()"}, model)
        self.assertEqual([a["group"] for a in report["areas"]], ["收支", "收支"])
        self.assertEqual(len(report["areas"]), 2)
        self.assertEqual(
            [e["description"] for e in report["connections"]],
            ["合计变化", "均值变化", "合计变化", "可在汇总页编辑"],
        )
        self.assertEqual(report["rejection_reasons"], {"关系字段不完整": 1})
        projection = [
            e for e in report["architecture"]["links"] if e["provenance"] == "AI"
        ]
        self.assertEqual(len(projection), 4)
        exposed = map_agent.with_features({}, report)["features"]
        self.assertEqual(exposed["items"], report["areas"])
        self.assertEqual(exposed["links"], report["connections"])

    def test_field_hints_are_scoped_to_packet_and_cannot_create_edges(self):
        sources = {
            "write": "record.searchText = normalized()\nsave({ owners, amount })",
            "read": "find(item.searchText)\nmatch(item.owners)",
            "tests/example": "read(fixture.searchText)",
        }

        def model(prompt, schema, **kwargs):
            context = json.loads(prompt.splitlines()[-1])
            hints = context["同名字段行（待核实）"]
            packet = context[map_evidence.SOURCE_KEY]
            for i, field in enumerate(("searchText", "owners")):
                self.assertEqual(
                    hints[field],
                    [
                        packet[path].splitlines()[i].split()[0]
                        for path in ("write", "read")
                    ],
                )
            return dict(answer(), areas=[note("E1", "读取"), note("E4", "更新")])

        self.assertEqual(self.analyze(sources, model)["connections"], [])
        self.assertFalse(
            map_evidence.field_hints({"a": "E1 own.total = 1\nE2 print(own.total)"})
        )
        self.assertFalse(
            map_evidence.field_hints(
                {"a": "E1 if x.total == 1", "b": "E2 display(y.total)"}
            )
        )

    def test_review_checks_all_operations_and_revalidates_the_same_source(self):
        files = {"queue": "stage()\nrelease()\narchive()"}
        calls = []

        def first(prompt, *args, **kwargs):
            calls.append(json.loads(prompt.splitlines()[-1])[map_evidence.SOURCE_KEY])
            return dict(
                answer(),
                areas=[
                    dict(note("E1", "准备"), code="A"),
                    dict(note("E2", "发布"), code="B"),
                ],
                connections=[
                    ["A", "B", "E1", "E2", "前置", "提交", "进入发布队列"],
                    ["A", "B", "E1", "E2", "前置", "提交", "保留发布时间"],
                ],
                flow=["A", "B"],
            )

        prior = self.analyze(files, first)
        original = json.dumps(prior, ensure_ascii=False)

        def review(prompt, shape, **kwargs):
            self.assertIn("checked", shape)
            data = json.loads(prompt.splitlines()[-1])
            calls.append(data[map_evidence.SOURCE_KEY])
            self.assertEqual(len(data["待核查图谱"]["connections"]), 2)
            return dict(
                checked=["F1", "F2"],
                remove=[],
                unsupported=[],
                areas=[dict(note("E3", "归档"), code="Z")],
                flow=[],
                connections=["F2 Z E2 E3 同步 归档 保留发布历史"],
            )

        result = self.analyze(files, review, prior)
        self.assertEqual(calls, [calls[0], calls[0]])
        self.assertEqual(result["connections"][:2], prior["connections"])
        self.assertEqual(result["flow"], prior["flow"])
        self.assertEqual(result["reading"], prior["reading"])
        self.assertEqual(result["review"]["checked_links"], 2)
        self.assertEqual(result["review"]["added_links"], 1)
        self.assertEqual(result["connections"][2]["evidence"][1]["line"], 3)
        self.assertEqual(json.dumps(prior, ensure_ascii=False), original)
        self.assertNotIn(
            "review", self.analyze(files, first, dict(prior, version="v0"))
        )
        self.assertNotIn("review", self.analyze(files, first, dict(prior, reading={})))
        broken = dict(prior, purpose=dict(prior["purpose"], line=50))
        self.assertNotIn("review", self.analyze(files, first, broken))

        for change in (
            dict(checked=["F1"]),
            dict(checked=["F1", "F1"]),
            dict(unsupported=["F2"]),
            dict(remove=[dict(id="R9", reason="无效编号")]),
            dict(remove=[dict(id="R1", reason="")]),
            dict(connections=["F2 Z E99 E3 状态 保存 记录归档"]),
            dict(flow=["F1", "unknown"]),
        ):
            with self.subTest(change=change), self.assertRaises(DesktopError):
                self.analyze(
                    files, lambda *a, **kw: dict(review(*a, **kw), **change), prior
                )

    def test_review_requires_explicit_removals_and_retains_parallel_edges(self):
        graph = {
            "areas": [dict(code="F1"), dict(code="F2")],
            "connections": {"R1": ["first"], "R2": ["second"]},
            "flow": [],
            "purpose": note(),
        }
        result = map_review.apply_review(
            graph,
            dict(
                checked=["F2", "F1"],
                areas=[],
                unsupported=[],
                remove=[dict(id="R2", reason="证据指向另一个目标")],
                connections=[],
                flow=[],
            ),
        )
        self.assertEqual(result["connections"], [["first"]])

    def test_compact_fields_preserve_evidence_and_distinct_effects(self):
        refs = {
            f"E{i}": dict(path=p, line=i)
            for i, p in enumerate(["write", "save", "view", "index", "unrelated"], 1)
        }
        response = dict(
            answer(),
            areas=[
                "A 录入 修改金额 E1,E2 保存金额",
                "B 统计 查看汇总 E3，E4 计算合计和均值",
            ],
            flow=["A", "B"],
            connections=[
                "A B 2 3 同步 合计随金额变化",
                "A B E2 E3 同步 均值随金额变化",
                "A B 2 3 同步 合计随金额变化",
                "A B 2 4 同步 排名发生变化",
                "A B 5 3 同步 不属于功能",
                "A B 1 99 同步 未提供",
                "A B 1 同步 不完整",
            ],
        )
        report = map_agent.verify(map_agent.compact_result(response), refs)
        self.assertEqual(len(report["connections"]), 3)
        self.assertEqual(report["connections"][0]["evidence"], [refs["E2"], refs["E3"]])
        self.assertEqual(report["connections"][1]["description"], "均值随金额变化")
        self.assertEqual(report["connections"][2]["evidence"][1], refs["E4"])
        self.assertEqual(report["rejected"], 3)
        self.assertEqual([s["title"] for s in report["flow"]], ["修改金额", "查看汇总"])
        with self.assertRaises(DesktopError):
            map_agent.compact_result(dict(response, areas=["A 缺少字段"]))

    def test_provider_limit_not_retried(self):
        attempts = []

        def invoke(*args, **kwargs):
            attempts.append(True)
            raise DesktopError("模型服务繁忙", 429)

        with self.assertRaisesRegex(DesktopError, "模型服务繁忙"):
            self.analyze({"main.py": "print(1)"}, invoke)
        self.assertEqual(len(attempts), 1)

    def test_empty_input_never_calls_model(self):
        with self.assertRaises(DesktopError):
            self.analyze(
                {"blank": "\n"}, lambda *a, **kw: self.fail("unexpected model request")
            )
