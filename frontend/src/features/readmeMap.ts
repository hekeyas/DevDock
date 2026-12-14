import type { FunctionalReport } from "./FeatureMap";

export const imageName = "feature-map.svg";

function line(value = "") {
  return value
    .replace(/[\s\p{Cc}\p{Cs}\u202a-\u202e\u2066-\u2069\ufffe\uffff]+/gu, " ")
    .trim();
}

// Keep user text separate from generated Markdown, HTML and diagram syntax.
function escapeXml(value: string) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&apos;");
}

function markdown(value: string) {
  return escapeXml(value).replace(
    /[\\|\x60*_[\]{}!~#@$^]/g,
    (c) => "&#" + c.charCodeAt(0) + ";",
  );
}

// Shorten only the visual labels. Preserve complete names and parallel effects in the tables.
function shorten(value: string, limit: number) {
  let width = 0,
    result = "";
  for (const char of value) {
    width += /[A-Zmw@%]/.test(char) ? 1 : /[ -~]/.test(char) ? 0.69 : 1;
    if (width > limit) return result + "…";
    result += char;
  }
  return result;
}

function mermaidText(value: string) {
  return shorten(value, 14).replace(
    /["&<>|#\x60%\\]/g,
    (c) => "#" + c.charCodeAt(0) + ";",
  );
}

type Peer = { title: string; action: string; count: number };

// Project only public-facing fields. IDs are used to build the view, never emitted.
export function readmeMap(report: FunctionalReport, selected?: string) {
  const tasks = report.areas.map((a) => ({
    id: a.id,
    title: line(a.title),
    group: line(a.group),
    text: line(a.text),
    incoming: new Map<string, Peer>(),
    outgoing: new Map<string, Peer>(),
  }));
  const byId = new Map(tasks.map((a) => [a.id, a]));
  const steps = report.flow.flatMap((s) => byId.get(s.id) ?? []);
  const links = [];
  function connect(
    side: Map<string, Peer>,
    other: (typeof tasks)[number],
    label: string,
  ) {
    const peer = side.get(other.id);
    if (peer) peer.count++;
    else side.set(other.id, { title: other.title, action: label, count: 1 });
  }
  for (const e of report.connections) {
    const a = byId.get(e.source),
      b = byId.get(e.target);
    if (!a || !b || a === b) continue;
    const label = line(e.label);
    connect(a.outgoing, b, label);
    connect(b.incoming, a, label);
    links.push({
      source: a.id,
      target: b.id,
      from: a.title,
      to: b.title,
      label,
      effect: line(e.description),
    });
  }
  // Prefer a task with both upstream and downstream effects, then the main flow.
  const flowIds = new Set(steps.map((t) => t.id));
  function score(t: (typeof tasks)[number]) {
    const a = t.incoming.size,
      b = t.outgoing.size;
    return (
      (a && b ? 10 : 0) +
      Math.min(a, 3) +
      Math.min(b, 3) +
      Number(flowIds.has(t.id)) * 0.5 +
      Math.min(40, a + b) / 100
    );
  }
  const focus =
    byId.get(selected ?? "") ??
    tasks.reduce((best, t) => (score(t) > score(best) ? t : best));
  function peers(side: Map<string, Peer>, direction: number) {
    const adjacent = flowIds.has(focus.id)
      ? steps[steps.indexOf(focus) + direction]
      : undefined;
    const rank = (id: string) =>
      Number(id === adjacent?.id) * 2 + Number(flowIds.has(id));
    return [...side]
      .sort(([a], [b]) => rank(b) - rank(a))
      .slice(0, 3)
      .map(([, p]) => p);
  }
  return {
    title: line(report.purpose.title),
    summary: line(report.purpose.text),
    steps: steps.map((a) => a.title),
    stepIds: steps.map((a) => a.id),
    tasks,
    links,
    focus,
    incoming: peers(focus.incoming, -1),
    outgoing: peers(focus.outgoing, 1),
  };
}

export type ReadmeMap = ReturnType<typeof readmeMap>;

function peerLabel(peer: Peer) {
  const extra = peer.count > 1 ? " +" + (peer.count - 1) : "";
  return shorten(peer.action || "关联", 13 - extra.length) + extra;
}

export function diagram(map: ReadmeMap) {
  const lines = [
    "flowchart LR",
    '  center["' + mermaidText(map.focus.title) + '"]',
  ];
  function add(peers: Peer[], incoming: boolean) {
    peers.forEach((peer, i) => {
      const name =
        (incoming ? "src" : "dst") + i + '["' + mermaidText(peer.title) + '"]';
      const arrow = ' -->|"' + mermaidText(peerLabel(peer)) + '"| ';
      lines.push(
        "  " + (incoming ? name + arrow + "center" : "center" + arrow + name),
      );
    });
  }
  add(map.incoming, true);
  add(map.outgoing, false);
  lines.push("  style center fill:#5546BD,stroke:#4335A4,color:#FFFFFF");
  return lines.join("\n");
}

export function lists(map: ReadmeMap) {
  return [
    {
      name: "全部功能",
      columns: ["功能", "主题", "说明"],
      rows: map.tasks.map((t) => [t.title, t.group, t.text]),
    },
    {
      name: "全部关联",
      columns: ["来源", "动作", "目标", "具体影响"],
      rows: map.links.map((l) => [l.from, l.label, l.to, l.effect]),
    },
  ].filter((t) => t.rows.length);
}

export function readmeMarkdown(map: ReadmeMap, svg: boolean, details: boolean) {
  const parts = ["<!-- devdock-map:start -->"];
  const focus = markdown(map.focus.title);
  if (svg) {
    parts.push(
      "![" +
        markdown(map.title) +
        " · " +
        focus +
        "的功能图谱](./" +
        imageName +
        ")",
    );
  } else {
    parts.push("## " + markdown(map.title) + " · 功能图谱");
    if (map.summary) parts.push(markdown(map.summary));
    parts.push(
      "**" + map.tasks.length + " 个功能 · " + map.links.length + " 条关联**",
    );
    if (map.steps.length)
      parts.push("**主要流程**　" + map.steps.map(markdown).join(" → "));
    if (map.incoming.length || map.outgoing.length) {
      parts.push(["```mermaid", diagram(map), "```"].join("\n"));
    } else {
      parts.push("**" + focus + "**　" + markdown(map.focus.text));
    }
  }
  if (details) {
    const row = (cells: string[]) => "| " + cells.join(" | ") + " |";
    for (const table of lists(map)) {
      parts.push(
        [
          "<details>",
          "<summary>" + table.name + "（" + table.rows.length + "）</summary>",
          "",
          row(table.columns),
          row(table.columns.map(() => "---")),
          ...table.rows.map((r) => row(r.map(markdown))),
          "",
          "</details>",
        ].join("\n"),
      );
    }
  }
  parts.push("<!-- devdock-map:end -->");
  return parts.join("\n\n") + "\n";
}

// Pure SVG for GitHub's image renderer. Text never shares a lane with a connector.
export function readmeCard(map: ReadmeMap) {
  const { incoming, outgoing, focus, steps } = map;
  const sides = Number(!!incoming.length) + Number(!!outgoing.length);
  const count = Math.max(1, incoming.length, outgoing.length);
  const graphTop = map.summary ? 102 : 78;
  const middle = graphTop + 54 + count * 42;
  const foot = middle + count * 42 + 26;
  const height = foot + (steps.length ? 82 : 0);
  const mainX = sides !== 1 ? 480 : incoming.length ? 680 : 280;
  const svg = [
    '<svg xmlns="http://www.w3.org/2000/svg" role="img" width="960" height="' +
      height +
      '" viewBox="0 0 960 ' +
      height +
      '">',
    "<title>" +
      escapeXml(map.title + " · " + focus.title + "的功能图谱") +
      "</title>",
    "<desc>" +
      escapeXml(
        [map.summary, focus.text, steps.join(" → ")]
          .filter(Boolean)
          .join(" · "),
      ) +
      "</desc>",
    `<style>
      text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;fill:#202640}
      .bg{fill:#fff;stroke:#dce1ef}
      .box{fill:#f7f9fd;stroke:#dce1ef}
      .muted{fill:#5c6684}
      .dim{fill:#dcd7ff}
      .primary{fill:#5446ba}
      .paper{fill:white}
      .rule{stroke:#e1e5f1}
      .wire{stroke:#9694d1}
      .tip{fill:#817dbe}
      @media(prefers-color-scheme:dark){
        text{fill:#edf0ff}
        .bg{fill:#101520;stroke:#364057}
        .box{fill:#1c2335;stroke:#37415a}
        .muted{fill:#b1bcd7}
        .rule{stroke:#30394f}
        .primary{fill:#5648bd}
      }
    </style>`,
    '<rect x="1" y="1" width="958" height="' +
      (height - 2) +
      '" rx="18" class="bg"/>',
  ];
  function text(
    x: number,
    y: number,
    size: number,
    value: string,
    limit: number,
    style = "",
    anchor = "middle",
    weight = 500,
  ) {
    svg.push(
      `<text x="${x}" y="${y}" font-size="${size}" font-weight="${weight}" text-anchor="${anchor}" class="${style}">${escapeXml(shorten(value, limit))}</text>`,
    );
  }
  function box(
    x: number,
    y: number,
    w: number,
    h: number,
    style: string,
    r = 11,
  ) {
    svg.push(
      `<rect x="${x}" y="${y}" width="${w}" height="${h}" class="${style}" rx="${r}"/>`,
    );
  }
  function rule(y: number) {
    svg.push(`<path d="M30 ${y}H930" class="rule"/>`);
  }
  box(30, 23, 34, 34, "primary", 10);
  svg.push(
    '<path d="M39 40h5q3 0 3-4t4-4h4m-11 8q3 0 3 4t4 4h4" stroke="white" stroke-width="1.8" fill="none"/><circle cx="39" cy="40" r="3" fill="white"/><circle cx="55" cy="32" r="3" fill="white"/><circle cx="55" cy="48" r="3" fill="white"/>',
  );
  text(77, 48, 23, map.title, 24, "", "start", 700);
  text(
    929,
    46,
    16,
    map.tasks.length + " 个功能   ·   " + map.links.length + " 条关联",
    25,
    "muted",
    "end",
    600,
  );
  if (map.summary) text(31, 81, 16, map.summary, 53, "muted", "start");
  rule(graphTop);
  const header = graphTop + 31;
  text(mainX, header, 14, sides ? "中心功能" : "功能概览", 15, "muted");
  box(mainX - 134, middle - 42, 268, 84, "primary", 13);
  text(mainX, middle - 5, 19, focus.title, 11, "paper", "middle", 700);
  text(mainX, middle + 21, 14, focus.group || "当前功能", 15, "dim");
  function branches(rows: Peer[], left: boolean, total: number) {
    if (!rows.length) return;
    const x = sides === 2 ? (left ? 30 : 686) : left ? 145 : 571;
    text(
      x + 122,
      header,
      14,
      (left ? "来源功能" : "影响的功能") +
        (total > rows.length ? "  ·  " + rows.length + " / " + total : ""),
      24,
      "muted",
    );
    rows.forEach((peer, i) => {
      const y = middle + (i - (rows.length - 1) / 2) * 84;
      const x1 = left ? x + 244 : mainX + 134,
        x2 = left ? mainX - 134 : x;
      const y1 = left ? y : middle,
        y2 = left ? middle : y;
      const bend = (x1 + x2) / 2;
      svg.push(
        `<path d="M${x1} ${y1}C${bend} ${y1} ${bend} ${y2} ${x2 - 8} ${y2}" fill="none" class="wire" stroke-width="1.8"/>`,
      );
      svg.push(`<path class="tip" d="M${x2 - 1} ${y2}l-9 -5v10Z"/>`);
      box(x, y - 34, 244, 68, "box");
      text(x + 122, y - 4, 17, peer.title, 11, "", "middle", 650);
      text(x + 122, y + 19, 14, peerLabel(peer), 14, "muted");
    });
  }
  branches(incoming, true, focus.incoming.size);
  branches(outgoing, false, focus.outgoing.size);
  if (steps.length) {
    rule(foot);
    const short =
      steps.length > 5
        ? [...steps.slice(0, 4), "另有 " + (steps.length - 4) + " 步"]
        : steps;
    text(31, foot + 46, 15, "主要流程", 6, "muted", "start", 600);
    const gap = 810 / short.length;
    short.forEach((step, i) => {
      text(
        120 + (i + 0.5) * gap,
        foot + 47,
        16,
        step,
        Math.floor((gap - 40) / 16),
        "",
        "middle",
        600,
      );
      if (i) text(120 + gap * i, foot + 48, 19, "→", 2, "muted");
    });
  }
  return svg.join("\n") + "\n</svg>";
}
