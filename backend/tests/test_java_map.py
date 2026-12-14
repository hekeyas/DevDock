import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.services import project_map, repository_links, map_agent, page_skills
from app.services.project_preferences import ProjectPreferences


class JavaMapTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()

    def repo(self, files, name="example"):
        root = self.base / name
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        for path, source in files.items():
            (root / path).parent.mkdir(exist_ok=True, parents=True)
            (root / path).write_text(source)
        return root

    def test_mixed_spring_project_from_page_to_implementation(self):
        api = "server/src/main/java/shop/web/Orders.java"
        impl = "core/inventory/LocalStock.java"
        root = self.repo(
            {
                "README.md": "# Shop\n\n**订单与库存**，提供在线预订。\n\n本地部署",
                "build.gradle.kts": "// build",
                "client/shop.tsx": """export function Shop() { return <h1>订单列表</h1> }
            export function load(key: string) {return fetch(`/orders/${key}`)}""",
                "server/Boot.java": "package shop; @SpringBootApplication class Boot {}",
                api: """package shop.web;
import shop.Stock;
@Tag(name="商品订购") @RestController
@RequestMapping(path="/orders")
class Orders {
  private final Stock stock;
  @Operation(summary="查看可用库存")
  @GetMapping("/{id}")
  public int available(String id) {
    return this.stock.find(id);
  }
}""",
                "core/Stock.java": "package shop; public interface Stock { int find(String id); }",
                impl: """package shop.inventory;
import shop.Stock;
@Service class LocalStock implements Stock {
    /** 查询现有库存。 */
    public int find(String id) { return 1; }
}""",
                "target/generated/Old.java": "@Controller class Old {}",
                "server/src/test/java/shop/Fake.java": 'class Fake { @GetMapping("/fake") public void test(){} }',
            }
        )
        graph = project_map.build(root)
        self.assertEqual(graph["languages"]["Java"], 5)
        self.assertEqual(graph["overview"]["description"], "订单与库存，提供在线预订。")
        self.assertIn("server/Boot.java", graph["overview"]["entries"])
        self.assertEqual(graph["overview"]["project_type"], "全栈应用")
        self.assertIn("build.gradle.kts", graph["manifests"])
        items = {i["id"]: i for i in graph["source_clues"]["items"]}
        self.assertEqual(items[api]["title"], "商品订购")
        self.assertIn("查看可用库存", items[api]["text"])
        self.assertEqual(
            items[api]["actions"][0],
            dict(label="查看可用库存", endpoint="GET /orders/{id}", path=api, line=8),
        )
        self.assertEqual(items["client/shop.tsx"]["title"], "订单列表")
        pairs = {(e["source"], e["target"]) for e in graph["source_clues"]["links"]}
        self.assertIn(("client/shop.tsx", api), pairs)
        self.assertIn((api, impl), pairs)
        self.assertTrue(
            any(
                "查看可用库存" in link.get("description", "")
                for link in graph["source_clues"]["links"]
                if link["target"] == impl
            )
        )
        self.assertEqual(graph["source_clues"]["summary"]["routes"], 1)
        steps = graph["architecture"]["flows"][0]["steps"]
        self.assertEqual([e["kind"] for e in steps], ["HTTP 请求", "处理函数", "调用"])
        self.assertEqual(steps[-1]["target"], impl + "#LocalStock.find")
        self.assertTrue(steps[-1]["inferred"])
        self.assertEqual(steps[-1]["line"], 10)
        snippet = project_map.excerpt(root, api, 8, graph["version"])
        self.assertIn("@GetMapping", snippet["lines"][8 - snippet["start"]])

    def test_mapping_variants_and_ignored_nonliteral_paths(self):
        root = self.repo(
            {
                "web/ReportApi.java": """@RequestMapping({"/v1","/v2"})
class ReportApi {
  @RequestMapping(path={"/publish","/share"},method={RequestMethod.PUT,RequestMethod.POST}) public void send(){}
  @GetMapping public void all(){}
  @GetMapping(BASE) public void dynamic(){}
  @GetMapping("${custom}") public void property(){}
  // @GetMapping("/gone")
  String text = "@GetMapping";
}""",
                "http/Books.java": """@jakarta.ws.rs.Path("/books")
class Books {
   @GET @Path("/{id}") public String get(int id){return "";}
   @POST public void add() {}
}""",
                "integration/Client.java": '@FeignClient("remote") interface Client { @GetMapping("/remote") void find(); }',
                "broken.java": "class Broken { void f(",
            }
        )
        graph = project_map.build(root)
        routes = {n["label"] for n in graph["nodes"] if n["kind"] == "route"}
        expected = {
            f"{method} /{version}/{suffix}"
            for method in ("PUT", "POST")
            for version in ("v1", "v2")
            for suffix in ("publish", "share")
        }
        self.assertEqual(
            routes, expected | {"GET /v1", "GET /v2", "GET /books/{id}", "POST /books"}
        )
        self.assertIn("broken.java", graph["invalid"])

    def test_plain_java_entry_point_and_library(self):
        root = self.repo(
            {
                "src/tool/Main.java": """package tool;
/** 批量整理文件。 */
class Main { public static void main(String[] args){ Catalog.build(); } }""",
                "lib/Catalog.java": """package tool;
class Catalog {
  /** 创建目录索引。 */
  public static void build() {}
  private void helper(){}
}""",
                "lib/Row.java": "package tool; public record Row(String id) {}",
            }
        )
        graph = project_map.build(root)
        self.assertEqual(graph["overview"]["project_type"], "Java 应用")
        self.assertEqual(graph["overview"]["entries"], ["src/tool/Main.java"])
        self.assertEqual(graph["source_clues"]["items"][0]["title"], "批量整理文件")
        self.assertEqual(
            graph["source_clues"]["links"][0]["target"], "lib/Catalog.java"
        )
        self.assertIn("lib/Row.java#Row", {n["id"] for n in graph["nodes"]})
        (root / "src/tool/Main.java").write_text("package tool; class Main {}")
        library = project_map.build(root)
        self.assertEqual(library["overview"]["project_type"], "Java 模块 / 库")
        self.assertEqual(library["source_clues"]["items"][0]["text"], "创建目录索引。")
        self.assertNotIn("helper", str(library["source_clues"]))

    def test_ambiguous_calls_never_choose_an_arbitrary_implementation(self):
        root = self.repo(
            {
                "api/Sender.java": "package api; public interface Sender { void send(); }",
                "impl/First.java": "package services; import api.Sender; class First implements Sender {public void send(){} }",
                "impl/Other.java": "package services; import api.Sender; class Other implements Sender {public void send(){} }",
                "other/Service.java": "package other; class Service {void process(int id){} }",
                "lib/Service.java": "package lib; class Service {void process(int id){} void process(String id){} }",
                "app/Entry.java": """package app; import api.*; import lib.Service;
class Entry {
  Sender sender;
  Service service;
  void run(){sender.send(); service.process(0);}
}""",
            }
        )
        graph = project_map.build(root)
        self.assertEqual(
            [e["target"] for e in graph["edges"] if e["kind"] == "调用"],
            ["api/Sender.java#Sender.send"],
        )
        self.assertEqual(sum(e["kind"] == "实现" for e in graph["edges"]), 2)

    def test_maven_dependency_matches_group_and_artifact(self):
        consumer = self.repo(
            {
                "app/pom.xml": """<project xmlns="http://maven.apache.org/POM/4.0.0">
<groupId>org.shop</groupId><artifactId>app</artifactId><dependencies>
<dependency><groupId>${project.groupId}</groupId><artifactId>stock</artifactId></dependency>
</dependencies></project>"""
            },
            "consumer",
        )
        provider = self.repo(
            {
                "pom.xml": "<project><parent><groupId>org.shop</groupId></parent><artifactId>stock</artifactId></project>"
            },
            "provider",
        )
        other = self.repo(
            {
                "pom.xml": "<project><groupId>other</groupId><artifactId>stock</artifactId></project>"
            },
            "other",
        )
        repos = [
            dict(id=i, full_name=p.name, directory=str(p))
            for i, p in enumerate([consumer, provider, other])
        ]
        links = repository_links.related(0, repos)["links"]
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["target"]["id"], 1)
        self.assertEqual(links[0]["package"], "org.shop:stock")
        with self.assertRaises(ValueError):
            repository_links.maven("<!DOCTYPE project><project/>")

    def test_static_service_evidence_for_agent(self):
        root = self.repo(
            {
                "Users.java": """@RestController class Users {
  Accounts accounts;
  @PostMapping("/register")
  public void create(){accounts.open();}
}""",
                "Accounts.java": """@Service class Accounts {
  public void open(){}
}""",
            }
        )

        def model(prompt, schema, *, tools, **kwargs):
            self.assertIsNone(tools)
            self.assertIn("/register", prompt)
            self.assertIn("accounts.open()", prompt)
            note = dict(title="注册", text="创建账户", evidence="E1")
            return dict(
                purpose=note,
                areas=[dict(note, code="A", group="", members=[])],
                connections=[],
                flow=["A"],
            )

        with patch.object(map_agent.agent_model, "structured", side_effect=model):
            report = map_agent.analyze(
                root,
                project_map.build(root),
                ProjectPreferences(),
                object(),
                page_skills.load("/local/1/map"),
            )
        self.assertEqual(report["purpose"]["title"], "注册")
