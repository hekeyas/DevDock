import type { ReadmeMap } from "./readmeMap";

type Task = ReadmeMap["tasks"][number];
type Link = ReadmeMap["links"][number];
type Node = Pick<Task, "title" | "text" | "group"> & {
  anchor: string;
  incoming: Map<Node, Link[]>;
  outgoing: Map<Node, Link[]>;
};

function escape(value: string) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

// Generate portable fragments independent of the selected starting point.
// Never use repository IDs, raw labels or filenames as link destinations.
function fragment(value: string) {
  let n = 2166136261;
  for (let i = 0; i < value.length; i++)
    n = Math.imul(n ^ value.charCodeAt(i), 16777619);
  return (n >>> 0).toString(36);
}

export function navigation(map: ReadmeMap) {
  const index = "dd-" + fragment(map.title);
  const nodes = new Map<string, Node>();
  const groups = new Map<string, Node[]>();
  const anchors = new Set<string>();
  for (const { id, title, text, group } of map.tasks) {
    let anchor = index + "-" + fragment(title);
    while (anchors.has(anchor)) anchor += "-2";
    anchors.add(anchor);
    const node: Node = {
      anchor,
      title,
      text,
      group,
      incoming: new Map(),
      outgoing: new Map(),
    };
    nodes.set(id, node);
    const topic = group || "其他功能";
    if (!groups.has(topic)) groups.set(topic, []);
    groups.get(topic)!.push(node);
  }
  function add(side: Map<Node, Link[]>, peer: Node, link: Link) {
    if (!side.has(peer)) side.set(peer, []);
    side.get(peer)!.push(link);
  }
  for (const link of map.links) {
    const a = nodes.get(link.source)!,
      b = nodes.get(link.target)!;
    add(a.outgoing, b, link);
    add(b.incoming, a, link);
  }
  const first = nodes.get(map.focus.id)!;
  return {
    index,
    first,
    groups,
    nodes: [first, ...Array.from(nodes.values()).filter((n) => n !== first)],
    flow: map.stepIds.map((id) => nodes.get(id)!),
    title: escape(map.title),
    summary: escape(map.summary),
    stats: map.tasks.length + " 个功能 · " + map.links.length + " 条关联",
  };
}

type Navigation = ReturnType<typeof navigation>;

function link(n: Node, website = "") {
  return (
    '<a href="' +
    escape(website) +
    "#" +
    n.anchor +
    '">' +
    escape(n.title) +
    "</a>"
  );
}

function nearby(side: Map<Node, Link[]>) {
  return (
    [...side]
      .map(
        ([peer, edges]) =>
          link(peer) + (edges.length > 1 ? " ×" + edges.length : ""),
      )
      .join("<br>") || "—"
  );
}

function effects(node: Node) {
  const rows: string[] = [];
  for (const [side, incoming] of [
    [node.incoming, true],
    [node.outgoing, false],
  ] as const) {
    for (const [peer, edges] of side)
      for (const e of edges) {
        const info = [e.label, e.effect]
          .filter(Boolean)
          .map(escape)
          .join(" · ");
        rows.push(
          "<li>" +
            (incoming ? "来自 " : "影响 ") +
            link(peer) +
            (info ? "　" + info : "") +
            "</li>",
        );
      }
  }
  return rows.length
    ? [
        "<details><summary>查看 " +
          rows.length +
          " 条关联的动作与影响</summary>",
        "<ul>",
        ...rows,
        "</ul></details>",
      ].join("\n")
    : "<p>暂无直接关联。</p>";
}

function panel(node: Node, index: string) {
  return [
    '<p><a name="' +
      node.anchor +
      '"></a><strong>' +
      escape(node.title) +
      '</strong>　<a href="#' +
      index +
      '">↑ 功能索引</a></p>',
    "<table>",
    "<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>",
    "<tbody><tr>",
    '<td align="right">' + nearby(node.incoming) + "</td>",
    '<td align="center"><strong>' +
      escape(node.title) +
      "</strong>" +
      (node.text ? "<br>" + escape(node.text) : "") +
      "</td>",
    "<td>" + nearby(node.outgoing) + "</td>",
    "</tr></tbody></table>",
    effects(node),
  ].join("\n");
}

// Custom anchors must remain visible even when the optional effect lists are closed.
export function navigationMarkdown(
  nav: Navigation,
  website = "",
  collapsed = false,
) {
  if (website && !publishedPage(website)) return "";
  const parts = [
    "<!-- devdock-map:start -->",
    collapsed
      ? "<details><summary>浏览功能图谱 · " + nav.stats + "</summary>"
      : "",
    '<h3><a name="' + nav.index + '"></a>' + nav.title + " · 功能图谱</h3>",
    nav.summary ? "<p>" + nav.summary + "</p>" : "",
    "<p><strong>" +
      nav.stats +
      "</strong>　" +
      (website
        ? "点击功能打开交互网页。"
        : "点击功能查看上下游，沿两侧链接继续浏览。") +
      "</p>",
    nav.flow.length
      ? "<p><strong>主要流程</strong>　" +
        nav.flow.map((n) => link(n, website)).join(" → ") +
        "</p>"
      : "",
    ...[...nav.groups].map(
      ([group, items]) =>
        "<p><strong>" +
        escape(group) +
        "</strong>　" +
        items.map((n) => link(n, website)).join(" · ") +
        "</p>",
    ),
    ...(website ? [] : nav.nodes.map((n) => panel(n, nav.index))),
    collapsed ? "</details>" : "",
    "<!-- devdock-map:end -->",
  ];
  return parts.filter(Boolean).join("\n\n") + "\n";
}

// Only links to an explicitly supplied, deployed HTML document go into a README.
export function publishedPage(value: string) {
  try {
    const url = new URL(value);
    if (
      url.protocol !== "https:" ||
      url.username ||
      url.password ||
      /[?#]/.test(url.href) ||
      !url.hostname.includes(".") ||
      url.hostname === "127.0.0.1"
    )
      return "";
    return url.href;
  } catch {
    return "";
  }
}

function column(side: Map<Node, Link[]>, heading: string) {
  return (
    "<section><h3>" +
    heading +
    " · " +
    side.size +
    "</h3>" +
    ([...side]
      .map(
        ([peer, edges]) =>
          '<div class="peer">' +
          link(peer) +
          edges
            .map(
              (e) =>
                "<p><b>" +
                escape(e.label || "关联") +
                "</b>" +
                (e.effect ? " · " + escape(e.effect) : "") +
                "</p>",
            )
            .join("") +
          "</div>",
      )
      .join("") || '<p class="empty">暂无关联</p>') +
    "</section>"
  );
}

function interactivePanel(n: Node) {
  return (
    '<article id="' +
    n.anchor +
    '">' +
    '<div class="center"><small>' +
    escape(n.group || "中心功能") +
    "</small><h2>" +
    escape(n.title) +
    "</h2><p>" +
    escape(n.text) +
    "</p></div>" +
    column(n.incoming, "来源功能 →") +
    column(n.outgoing, "→ 影响的功能") +
    "</article>"
  );
}

// CSS fragment navigation works offline, including browser back/forward and deep links.
// Only the last panel is shown when there is no matching fragment.
export function interactivePage(nav: Navigation) {
  const activeItem =
    [
      `main:not(:has(article:target)) aside a[href="#${nav.first.anchor}"]`,
      ...nav.nodes.map(
        ({ anchor }) =>
          `main:has(#${anchor}:target) aside a[href="#${anchor}"]`,
      ),
    ].join(",\n") +
    "{background:var(--wash);color:var(--accent);font-weight:650}";
  const index = [...nav.groups]
    .map(
      ([g, nodes]) =>
        "<section><h3>" +
        escape(g) +
        "</h3>" +
        nodes.map((n) => link(n)).join("") +
        "</section>",
    )
    .join("");
  return [
    '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    "<title>" +
      nav.title +
      " · 功能图谱</title><style>" +
      pageStyle +
      activeItem +
      "</style></head><body>",
    "<header><h1>" +
      nav.title +
      "</h1><small>" +
      nav.stats +
      "</small></header>",
    nav.flow.length
      ? "<nav>主要流程　" +
        nav.flow.map((n) => link(n)).join("　→　") +
        "</nav>"
      : "",
    '<main><aside aria-label="功能索引">' +
      index +
      '</aside><div class="panels">',
    ...nav.nodes.slice(1).map(interactivePanel),
    interactivePanel(nav.first),
    "</div></main></body></html>",
  ].join("\n");
}

// The standalone file has no external fonts, stylesheets, scripts or service dependencies.
const pageStyle = `
*{box-sizing:border-box}
:root{color-scheme:light dark;--paper:#fff;--line:#dfe4ee;--bg:#f6f8fc;--text:#20263b;--muted:#5d6880;--accent:#5146b9;--wash:#eeecff}
@media(prefers-color-scheme:dark){:root{--paper:#171b26;--line:#343c53;--bg:#10141e;--text:#eef1fb;--muted:#b2bed6;--accent:#bbb5ff;--wash:#313054}}
body{margin:auto;max-width:1320px;font:14px/1.6 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--text);height:100vh;height:100dvh;display:flex;flex-direction:column}
a{color:var(--accent);font-weight:600;text-decoration:none}
a:hover{text-decoration:underline}
a:focus-visible{outline:2px solid var(--accent);outline-offset:-2px;border-radius:4px}
header,nav,aside{background:var(--paper)}
header{display:flex;gap:10px;padding:14px 18px 10px;align-items:center;justify-content:space-between}
h1,h2,h3,p{margin:0;overflow-wrap:anywhere}
h1{font-size:18px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
header small,nav{color:var(--muted);white-space:nowrap;font-size:13px}
nav{padding:2px 18px 14px;overflow-x:auto;flex:none}
main{display:grid;grid-template-columns:clamp(145px,19%,220px) minmax(0,1fr);flex:1;min-height:0;border-top:1px solid var(--line)}
aside,article>section{overflow:auto;scrollbar-width:thin;overscroll-behavior:contain}
aside{padding:6px 12px 15px;border-right:1px solid var(--line)}
h3{font-size:12px;color:var(--muted);letter-spacing:.04em;margin:14px 0 6px}
aside h3{padding-left:7px}
aside a{display:block;color:var(--text);padding:6px 7px;font-size:13px;font-weight:500;border-radius:6px;overflow-wrap:anywhere}
aside a:hover{background:var(--wash);color:var(--accent);text-decoration:none}
.panels{min-height:0}
article{height:100%;display:none;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding:0 12px 12px}
article:target,article:last-child{display:grid}
article:target~article:last-child{display:none}
.center{grid-area:1/2;align-self:center;text-align:center;border-radius:15px;background:#5546ba;color:white;padding:20px 13px;max-height:90%;overflow:auto;box-shadow:0 6px 18px #31287824}
.center small{color:#e1ddff}
h2{font-size:18px;margin:5px 0 9px}
.center p,.peer p,.empty{font-size:13px}
article>section{padding:0 3px 12px}
article h3{position:sticky;top:0;background:var(--bg);margin:0;padding:12px 0 9px;z-index:1}
.peer{border-radius:10px;margin-bottom:9px;padding:11px 13px;background:var(--paper);border:1px solid var(--line);overflow-wrap:anywhere;position:relative}
.peer:hover,.peer:focus-within{border-color:var(--accent)}
.peer a:after{position:absolute;inset:0;content:""}
.peer p,.empty{margin-top:6px;color:var(--muted)}
.peer b{font-weight:550;color:var(--text)}
@media(max-width:720px){
main{grid-template-columns:1fr;grid-template-rows:auto minmax(0,1fr)}
aside{display:flex;gap:6px;border-bottom:1px solid var(--line);border-right:none;padding:9px 12px}
aside section{display:contents}aside h3{display:none}
aside a{white-space:nowrap;border:1px solid var(--line);padding:4px 10px}
article{grid-template-columns:repeat(2,minmax(0,1fr));grid-template-rows:auto minmax(0,1fr);padding:11px 8px 0;gap:4px}
.center{grid-area:1/1/2/3;max-height:25vh;padding:12px 14px;margin:0 3px}
.center small{display:none}h2{font-size:16px;margin:0 0 4px}
.peer{padding:9px}
}
`;
