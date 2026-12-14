import test from "node:test";
import assert from "node:assert/strict";
import {
  readmeMap,
  readmeMarkdown,
  readmeCard,
} from "../src/features/readmeMap.ts";
import {
  navigation,
  navigationMarkdown,
  interactivePage,
  publishedPage,
} from "../src/features/readmeNavigation.ts";

function report() {
  const areas = [
    "发布草稿",
    "查看动态",
    "筛选动态",
    "编辑标签",
    "查看统计",
  ].map((title, i) => ({
    id: "user:" + i,
    title,
    text: "功能" + i,
    group: "动态",
    path: "src/local.py",
    line: 24,
  }));
  return {
    manual: true,
    purpose: { title: "团队主页", text: "成员可发布和查看动态" },
    areas,
    connections: [
      [0, 1],
      [0, 1],
      [1, 0],
      [1, 2],
      [1, 3],
      [1, 4],
    ].map(([from, to], i) => ({
      source: areas[from].id,
      target: areas[to].id,
      label: "触发" + i,
      description: "结果" + i,
      evidence: [{ path: "private/source", line: 3 }],
    })),
    flow: [areas[0], areas[1], areas[2]],
  };
}

test("the overview limits fan-out but the full section retains every directed effect", () => {
  const m = readmeMap(report());
  assert.equal(m.focus.id, "user:1");
  assert.equal(m.outgoing.length, 3);
  assert.equal(m.incoming[0].count, 2);
  const md = readmeMarkdown(m, false, true);
  assert.match(md, /触发0 \+1/);
  assert.match(md, /发布草稿 → 查看动态 → 筛选动态/);
  assert.match(md, /全部关联（6）/);
  for (let i = 0; i < 6; i++) assert.equal(md.split("结果" + i).length, 2);
  for (const output of [md, readmeCard(m), readmeMarkdown(m, true, true)])
    assert.doesNotMatch(output, /src\/local|private\/source|user:|localhost/);
});

test("export uses saved, edited names and the chosen center, even for older flow entries", () => {
  const input = report();
  input.areas[0] = { ...input.areas[0], title: "创建动态" };
  const m = readmeMap(input, "user:0");
  const md = readmeMarkdown(m, false, false);
  assert.match(md, /center\["创建动态"\]/);
  assert.doesNotMatch(md, /发布草稿|<details>/);
  const image = readmeMarkdown(m, true, false);
  assert.match(image, /\]\(\.\/feature-map\.svg\)/);
  assert.doesNotMatch(image, /mermaid|<details>/);
  assert.match(readmeCard(m), /创建动态/);
});

test("special characters cannot create new diagram lines, elements, rows or fences", () => {
  const input = report();
  input.areas[0].title = 'A|B" <x>\nC `&';
  input.areas[0].text = "</details>\n\n| x | y |";
  input.connections[0].label = 'a|b"]\nend';
  input.purpose.text = "</style>\n\n```mermaid\n<img>";
  input.connections[0].description = "a\nb|c";
  const m = readmeMap(input, "user:0");
  const md = readmeMarkdown(m, false, true);
  assert.equal(md.match(/```/g).length, 2);
  assert.equal(md.match(/<\/details>/g).length, 2);
  assert.match(md, /a b&#124;c/);
  assert.doesNotMatch(md, /<img>|<x>|^end$/m);
  const svg = readmeCard(m);
  assert.doesNotMatch(svg, /<img>|<x>/);
  assert.equal(svg.match(/<\/style>/g).length, 1);
});

test("isolated tasks remain readable and long titles stay in the full list", () => {
  const input = report();
  input.areas = [{ ...input.areas[0], title: "W".repeat(100) }];
  input.flow = [];
  input.connections = [];
  const m = readmeMap(input);
  assert.match(readmeCard(m), /W{11}…/);
  const md = readmeMarkdown(m, false, true);
  assert.ok(md.includes("W".repeat(100)));
  assert.doesNotMatch(md, /mermaid|全部关联|主要流程|undefined/);
  assert.ok(md.includes("功能0"));
});

test("README links resolve to visible centered cards with all actions in both directions", () => {
  const input = report();
  const nav = navigation(readmeMap(input, "user:1"));
  const md = navigationMarkdown(nav);
  const anchors = [...md.matchAll(/<a name="([^"]+)"/g)].map(
    (match) => match[1],
  );
  assert.equal(new Set(anchors).size, input.areas.length + 1);
  assert.equal(anchors[1], nav.first.anchor);
  for (const link of md.matchAll(/href="#([^"]+)"/g))
    assert.ok(anchors.includes(link[1]));
  assert.equal(md.match(/<table>/g).length, input.areas.length);
  assert.equal(md.match(/<li>/g).length, 2 * input.connections.length);
  for (const e of input.connections)
    assert.equal(md.split(e.description).length, 3);
  assert.match(md, /发布草稿<\/a> ×2/);
  assert.match(md, /影响 <a [^>]+>发布草稿<\/a>　触发2/);
  assert.match(md, /来自 <a [^>]+>发布草稿<\/a>　触发0/);
  assert.doesNotMatch(
    md,
    /<img|<script|<style|user:|src\/local|private\/source|localhost/,
  );
  const collapsed = navigationMarkdown(nav, "", true);
  assert.ok(collapsed.indexOf("<details>") < collapsed.indexOf("<a name="));
  assert.ok(
    collapsed.lastIndexOf("</details>") > collapsed.lastIndexOf("</table>"),
  );
});

test("links into the standalone page retain targets after changing initial focus", () => {
  const input = report();
  const nav = navigation(readmeMap(input, "user:0"));
  const page = interactivePage(nav);
  const url = "https://example.github.io/repo/feature-map.html";
  const links = navigationMarkdown(navigation(readmeMap(input, "user:1")), url);
  assert.equal(page.match(/<article id=/g).length, input.areas.length);
  assert.ok(page.includes("article:target"));
  assert.doesNotMatch(
    page,
    /<script|localhost|private\/source|src\/local|user:/,
  );
  assert.doesNotMatch(links, /<table>/);
  for (const n of nav.nodes) {
    assert.ok(links.includes('href="' + url + "#" + n.anchor + '"'));
    assert.ok(page.includes('<article id="' + n.anchor + '">'));
  }
  for (const bad of [
    "javascript:alert(1)",
    "https://example.com/a#b",
    "https://name@example.com/",
    "https://example.com/a?id=3",
    "http://localhost:3100/",
  ]) {
    assert.equal(publishedPage(bad), "");
    assert.equal(navigationMarkdown(nav, bad), "");
  }
});

test("isolated tasks, duplicate titles and markup never create missing or extra targets", () => {
  const input = report();
  const title = '</h2><img src="example"> \n # | x';
  input.areas[0].title = title;
  input.areas.push({ id: "user:5", title, text: "独立的功能" });
  input.connections[0].label = '</li><a href="wrong">';
  const nav = navigation(readmeMap(input, "user:5"));
  const page = interactivePage(nav);
  const md = navigationMarkdown(nav);
  assert.equal(new Set(nav.nodes.map((n) => n.anchor)).size, 6);
  assert.match(md, /暂无直接关联/);
  assert.match(page, /暂无关联/);
  for (const out of [page, md]) {
    assert.doesNotMatch(out, /<img|href="wrong"/);
    assert.ok(out.includes("&lt;img"));
  }
});
