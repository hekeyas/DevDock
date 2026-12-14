"use client";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { linkHorizontal } from "d3-shape";
import { select } from "d3-selection";
import { zoom, zoomIdentity } from "d3-zoom";
import { desktop } from "@/lib/api/desktop";
import { GraphText } from "./GraphText";
import m from "./ProjectMap.module.css";

type Source = { path: string; line: number };
export type HttpSite = Source & { endpoint: string; via: string[] };
export interface PageRoute {
  area: string;
  path: string;
  route: string;
  confirmed: boolean;
  evidence: Source;
  requests: HttpSite[];
}
export type NavigationSite = Source & {
  source: string | null;
  target: string | null;
  kind: string;
  event?: string | null;
  url: string;
};
const guardId = "@guard";
function navLabel(site: NavigationSite) {
  if (site.event === "click") return "点击跳转";
  return (
    (
      {
        link: "页面链接",
        push: "代码跳转",
        replace: "替换路由",
        guard: "守卫重定向",
        open: "打开窗口",
        back: "历史返回",
        forward: "历史前进",
        go: "历史跳转",
      } as Record<string, string>
    )[site.kind] ?? site.kind
  );
}
export type ModuleEdge = Source & {
  source: string;
  target: string;
  label: string;
  count?: number;
  inferred?: boolean;
};
interface Area {
  id: string;
  label: string;
}
interface Tile {
  id: string;
  label: string;
  hint: string;
  x: number;
  y: number;
  click: () => void;
}
interface Wire {
  a: Tile;
  b: Tile;
  label: string;
  click: () => void;
  inferred?: boolean;
}

const box = 250;
const margin = 10;
const gap = 160;
const middle = margin + box + gap;
const right = middle + box + gap;
const canvasWidth = right + box + margin;
const pathLine = linkHorizontal();
export function FrontendRelations({
  repo,
  version,
  areas,
  edges,
  pages,
  globals,
  navigation,
  area,
  onArea,
}: {
  repo: number;
  version: string;
  areas: Area[];
  edges: ModuleEdge[];
  pages: PageRoute[];
  globals: HttpSite[];
  navigation: NavigationSite[];
  area?: Area;
  onArea: (s: string) => void;
}) {
  const [mode, setMode] = useState<
    "modules" | "navigation" | "pages" | "global"
  >(pages.some((p) => !area || p.area === area.id) ? "navigation" : "modules");
  const [filter, setFilter] = useState(""),
    [picked, setPicked] = useState(""),
    [offset, setOffset] = useState(0);
  const [source, setSource] = useState<Source>();

  const svg = useRef<SVGSVGElement>(null),
    layer = useRef<SVGGElement>(null),
    reset = useRef(() => {});
  const endpoint = "/checkouts/" + repo + "/map";
  const available = edges;
  const preview = useQuery({
    queryKey: ["project-map-source", repo, version, source?.path, source?.line],
    queryFn: () =>
      desktop<{ start: number; lines: string[] }>(
        endpoint +
          "/source?" +
          new URLSearchParams({
            version,
            path: source!.path,
            line: String(source!.line),
          }),
      ),
    enabled: !!source,
    retry: false,
  });
  const inScope = pages.filter((p) => !area || p.area === area.id);
  const filtered = inScope.filter((p) =>
    (p.route + " " + p.path + " " + p.requests.map((r) => r.endpoint).join(" "))
      .toLowerCase()
      .includes(filter.toLowerCase()),
  );
  const navMode = mode === "navigation";
  const [evidenceSites, setEvidenceSites] = useState<NavigationSite[]>([]);
  const [crossArea, setCrossArea] = useState(false);
  const options =
    navMode && crossArea
      ? pages.filter((p) =>
          p.route.toLowerCase().includes(filter.toLowerCase()),
        )
      : filtered;
  const neighbors = new Map<string, Set<string>>();
  for (const site of navigation) {
    if (!site.source || !site.target || site.source === site.target) continue;
    for (const [key, other] of [
      [site.source, site.target],
      [site.target, site.source],
    ]) {
      if (!neighbors.has(key)) neighbors.set(key, new Set());
      neighbors.get(key)!.add(other);
    }
  }
  const defaultPage = navMode
    ? options.reduce<PageRoute | undefined>(
        (best, p) =>
          !best ||
          (neighbors.get(p.path)?.size ?? 0) >
            (neighbors.get(best.path)?.size ?? 0)
            ? p
            : best,
        undefined,
      )
    : options[0];
  const guards = navigation.some((s) => s.source === null);
  const guardFocus = navMode && picked === guardId && guards;
  const page = guardFocus
    ? undefined
    : (options.find((p) => p.path === picked) ?? defaultPage);
  const focusId = guardFocus ? guardId : page?.path;
  function focusRoute(path: string) {
    setPicked(path);
    setFilter("");
    setOffset(0);
    setSource(undefined);
    setEvidenceSites([]);
    if (area && pages.some((p) => p.path === path && p.area !== area.id))
      setCrossArea(true);
  }
  function openSites(sites: NavigationSite[]) {
    setEvidenceSites(sites);
    setSource(sites[0]);
  }
  const localSites = navigation.filter(
    (s) =>
      (s.source ?? guardId) === focusId && (!s.target || s.target === focusId),
  );
  const modules = areas.filter(
    (g) =>
      (!area || g.id === area.id) &&
      (g.id + g.label).toLowerCase().includes(filter.toLowerCase()),
  );
  const module = area ?? modules.find((g) => g.id === picked);
  const name = (id: string) => areas.find((g) => g.id === id)?.label ?? id;
  const tiles: Tile[] = [],
    wires: Wire[] = [];
  function tile(
    id: string,
    label: string,
    hint: string,
    x: number,
    y: number,
    click: () => void,
  ) {
    const t = { id, label, hint, x, y, click };
    tiles.push(t);
    return t;
  }
  function wire(
    a: Tile,
    b: Tile,
    label: string,
    click: () => void,
    inferred = false,
  ) {
    wires.push({ a, b, label, click, inferred });
  }
  const per = 6;
  let count = 0,
    height = 145;
  function drawRequests(
    requests: HttpSite[],
    rootLabel: string,
    rootHint: string,
    rootClick: () => void,
  ) {
    count = requests.length;
    const slice = requests.slice(offset, offset + per);
    height = Math.max(145, slice.length * 76 + 24);
    const center = tile(
      "page",
      rootLabel,
      rootHint,
      mode === "pages" ? middle : margin,
      height / 2 - 22,
      rootClick,
    );
    if (mode === "pages" && page) {
      const owner = tile(
        "module",
        name(page.area),
        "业务模块",
        margin,
        height / 2 - 22,
        () => onArea(page.area),
      );
      wire(owner, center, "页面", () => setSource(page.evidence));
    }
    slice.forEach((r, i) => {
      const open = () => setSource(r);
      const t = tile(
        "request" + i,
        r.endpoint,
        r.via.length ? "经 " + r.via.join(" → ") : r.path + ":" + r.line,
        right,
        i * 76 + 14,
        open,
      );
      wire(center, t, r.via.length ? "间接" : "请求", open, !!r.via.length);
    });
  }
  if (navMode && focusId) {
    const adjacent = new Map<
      string,
      { id: string; incoming: boolean; sites: NavigationSite[] }
    >();
    for (const site of navigation) {
      const from = site.source ?? guardId;
      if (
        !site.target ||
        from === site.target ||
        (from !== focusId && site.target !== focusId)
      )
        continue;
      const incoming = site.target === focusId,
        id = incoming ? from : site.target;
      const key = (incoming ? "from:" : "to:") + id;
      if (!adjacent.has(key)) adjacent.set(key, { id, incoming, sites: [] });
      adjacent.get(key)!.sites.push(site);
    }
    const rows = [...adjacent.values()];
    const incomingRows = rows.filter((r) => r.incoming),
      outgoingRows = rows.filter((r) => !r.incoming);
    count = Math.max(incomingRows.length, outgoingRows.length);
    height = Math.max(
      140,
      Math.min(per, Math.max(0, count - offset)) * 76 + 24,
    );
    const center = tile(
      "focus",
      page?.route ?? "全局路由守卫",
      page ? "当前页面 · 查看路由依据" : "导航前检查",
      middle,
      height / 2 - 22,
      () => {
        if (page) {
          setEvidenceSites([]);
          setSource(page.evidence);
        } else openSites(navigation.filter((s) => s.source === null));
      },
    );
    for (const column of [incomingRows, outgoingRows]) {
      column
        .slice(offset, offset + per)
        .forEach(({ id, incoming, sites }, i) => {
          const other = pages.find((p) => p.path === id);
          const label = other?.route ?? "全局路由守卫";
          const labels = [...new Set(sites.map(navLabel))].join(" / ");
          const node = tile(
            (incoming ? "from:" : "to:") + id,
            label,
            (incoming ? "来源页面" : "目标页面") +
              " · " +
              sites.length +
              " 处跳转",
            incoming ? margin : right,
            ((i + 0.5) * height) / Math.min(per, column.length - offset) - 22,
            () => focusRoute(id),
          );
          wire(incoming ? node : center, incoming ? center : node, labels, () =>
            openSites(sites),
          );
        });
    }
  } else if (mode === "modules" && !module) {
    const matching = new Set(modules.map((g) => g.id));
    const pairs = new Map<string, ModuleEdge>();
    for (const edge of [...available].sort(
      (a, b) => (b.count ?? 1) - (a.count ?? 1),
    )) {
      if (!matching.has(edge.source) && !matching.has(edge.target)) continue;
      const id = JSON.stringify([edge.source, edge.target, edge.label]);
      if (!pairs.has(id)) pairs.set(id, edge);
    }
    const rows = [...pairs.values()].slice(offset, offset + per);
    count = pairs.size;
    const columns = [...new Set(rows.map((e) => e.source))],
      targets = [...new Set(rows.map((e) => e.target))];
    height = Math.max(
      145,
      Math.max(columns.length, targets.length) * 78 + 20,
      rows.length * 42 + 20,
    );
    function column(ids: string[], left: boolean) {
      return new Map(
        ids.map((id, i) => [
          id,
          tile(
            (left ? "left:" : "right:") + id,
            name(id),
            id,
            left ? margin : right,
            (i + 0.5) * (height / ids.length) - 22,
            () => onArea(id),
          ),
        ]),
      );
    }
    const from = column(columns, true),
      to = column(targets, false);
    for (const edge of rows)
      wire(
        from.get(edge.source)!,
        to.get(edge.target)!,
        edge.label,
        () => setSource(edge),
        !!edge.inferred,
      );
  } else if (mode === "modules" && module) {
    const related = available.filter(
      (e) => e.source === module.id || e.target === module.id,
    );
    count = related.length;
    const slice = related.slice(offset, offset + per);
    height = Math.max(145, slice.length * 76 + 24);
    const center = tile(
      "focus",
      module.label,
      module.id,
      middle,
      height / 2 - 22,
      () => {
        onArea(module.id);
        if (pages.some((p) => p.area === module.id)) setMode("pages");
      },
    );
    slice.forEach((r, i) => {
      const incoming = r.target === module.id,
        other = incoming ? r.source : r.target;
      const t = tile(
        "area" + i,
        name(other),
        other,
        incoming ? margin : right,
        i * 76 + 14,
        () => onArea(other),
      );
      wire(
        incoming ? t : center,
        incoming ? center : t,
        r.label,
        () => setSource(r),
        !!r.inferred,
      );
    });
  } else if (mode === "pages" && page)
    drawRequests(
      page.requests,
      page.route,
      page.confirmed ? "路由声明已匹配" : "文件路由推断",
      () => setSource(page.evidence),
    );
  else if (mode === "global")
    drawRequests(
      globals.filter((r) =>
        r.endpoint.toLowerCase().includes(filter.toLowerCase()),
      ),
      "应用入口",
      "启动及全局守卫",
      () => {
        if (globals[0]) setSource(globals[0]);
      },
    );
  // A many-to-many overview can have several edges with identical midpoints.
  // Give each one a separate row in the unused middle column.
  const lanes =
    mode === "modules" && !module
      ? [...wires].sort((a, b) => a.a.y + a.b.y - b.a.y - b.b.y)
      : [];
  const view = [mode, module?.id, page?.path, offset, area?.id].join("|");
  useEffect(() => {
    if (!svg.current || !layer.current) return;
    const target = select(svg.current),
      g = select(layer.current);
    const behavior = zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.6, 3])
      .filter((e) => e.type === "wheel" || !e.target.closest('[role="button"]'))
      .on("zoom", (e) => g.attr("transform", e.transform.toString()));
    target.call(behavior).on("dblclick.zoom", null);
    reset.current = () => target.call(behavior.transform, zoomIdentity);
    reset.current();
    return () => {
      target.on(".zoom", null);
    };
  }, [view]);
  function activate(fn: () => void) {
    return {
      role: "button",
      tabIndex: 0,
      onClick: fn,
      onKeyDown: (e: React.KeyboardEvent) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          fn();
        }
      },
    };
  }
  function switchMode(v: typeof mode) {
    setMode(v);
    setCrossArea(false);
    setEvidenceSites([]);
    setFilter("");
    setPicked("");
    setOffset(0);
    setSource(undefined);
  }
  return (
    <section className={m.atlas} aria-label="项目关系图">
      <header>
        <div>
          <strong>{area?.label ?? "全项目"}</strong>
          <small>
            {mode === "modules"
              ? "静态索引 · 已识别的跨目录引用"
              : navMode
                ? "左侧为来源，右侧为去向。点击页面继续追踪，点击箭头查看跳转代码。"
                : mode === "pages"
                  ? inScope.length +
                    " 条路由 · " +
                    inScope.filter((p) => p.confirmed).length +
                    " 条匹配路由声明"
                  : "应用级请求，独立于具体页面"}
          </small>
        </div>
        {(["modules", "navigation", "pages", "global"] as const)
          .filter(
            (v) =>
              v === "modules" ||
              (v === "global" ? globals.length : pages.length),
          )
          .map((v) => (
            <button
              key={v}
              aria-pressed={v === mode}
              onClick={() => switchMode(v)}
            >
              {
                {
                  modules: "模块关系",
                  pages: "页面与请求",
                  navigation: "页面路由图",
                  global: "全局请求",
                }[v]
              }
            </button>
          ))}
        <button onClick={() => reset.current()}>复位</button>
      </header>
      <div className={m.relationPicker}>
        <input
          aria-label="搜索关系图"
          placeholder={
            mode === "modules"
              ? "搜索模块"
              : navMode
                ? "搜索页面路由"
                : "搜索路由或请求路径"
          }
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value);
            if (guardFocus) setPicked("");
            setEvidenceSites([]);
            setOffset(0);
            setSource(undefined);
          }}
        />
        {mode !== "global" && (
          <select
            aria-label={mode === "modules" ? "当前模块" : "页面路由"}
            value={(mode === "modules" ? module?.id : focusId) ?? ""}
            onChange={(e) => {
              setPicked(e.target.value);
              setEvidenceSites([]);
              setOffset(0);
              setSource(undefined);
            }}
          >
            {navMode && guards && <option value={guardId}>全局路由守卫</option>}
            {mode === "modules" && !area && (
              <option value="">全部模块关系</option>
            )}
            {mode === "modules"
              ? modules.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.label} · {g.id}
                  </option>
                ))
              : options.map((p) => (
                  <option key={p.path} value={p.path}>
                    {p.route}
                  </option>
                ))}
          </select>
        )}
      </div>
      {tiles.length > 0 && (
        <svg
          ref={svg}
          className={m.canvas + " " + m.relationsCanvas}
          viewBox={`0 0 ${canvasWidth} ${height}`}
          aria-label={navMode ? "页面导航关系画布" : "模块和路由关系画布"}
        >
          <defs>
            <marker
              id="contract-arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto"
            >
              <path d="M0 0L10 5L0 10" fill="currentColor" />
            </marker>
          </defs>
          <g ref={layer}>
            {wires.map((w, i) => {
              const start: [number, number] = [w.a.x + box, w.a.y + 22],
                end: [number, number] = [w.b.x, w.b.y + 22];
              const x = (start[0] + end[0]) / 2;
              const y = lanes.length
                ? ((lanes.indexOf(w) + 0.5) * height) / lanes.length
                : (start[1] + end[1]) / 2;
              const half = w.label.length > 5 ? 64 : 36;
              const leftEnd: [number, number] = [x - half, y];
              const rightStart: [number, number] = [x + half, y];
              const d =
                pathLine({ source: start, target: leftEnd })! +
                pathLine({ source: rightStart, target: end })!;
              return (
                <g
                  key={i}
                  {...activate(w.click)}
                  aria-label={w.label + " · 查看依据"}
                  className={m.edge}
                >
                  <title>{w.label}</title>
                  <path
                    d={d}
                    stroke="transparent"
                    strokeWidth={18}
                    fill="none"
                  />
                  <path
                    d={d}
                    fill="none"
                    stroke="currentColor"
                    strokeDasharray={w.inferred ? "5 3" : undefined}
                    markerEnd="url(#contract-arrow)"
                  />
                  <rect
                    className={m.edgeBadge}
                    x={x - half}
                    y={y - 11}
                    width={half * 2}
                    height={22}
                    rx={6}
                  />
                  <GraphText
                    x={x}
                    y={y + 4}
                    width={half * 2 - 12}
                    textAnchor="middle"
                    text={w.label}
                  />
                </g>
              );
            })}
            {tiles.map((t) => (
              <g
                key={t.id}
                {...activate(t.click)}
                aria-label={t.label}
                className={m.tile}
                transform={`translate(${t.x},${t.y})`}
              >
                <title>{t.label + " · " + t.hint}</title>
                <rect width={box} height={44} rx={6} />
                <GraphText
                  x={10}
                  y={17}
                  width={box - 20}
                  text={t.label}
                  keepEnd
                />
                <GraphText
                  x={10}
                  y={35}
                  width={box - 20}
                  className={m.tileMeta}
                  text={t.hint}
                  keepEnd
                />
              </g>
            ))}
          </g>
        </svg>
      )}
      {!count && (
        <p>
          {mode === "modules"
            ? "当前选择未发现跨模块关系。"
            : navMode && focusId
              ? "未发现与其他页面之间可静态确认的跳转。"
              : mode === "pages" && page
                ? "该页暂未定位到请求调用点。"
                : "未找到匹配项。"}
        </p>
      )}
      {navMode && localSites.length > 0 && (
        <details key={focusId} className={m.localSites}>
          <summary>同页或目标未确定的跳转（{localSites.length}）</summary>
          {localSites.map((site, i) => (
            <p key={i}>
              <button onClick={() => openSites([site])}>
                {navLabel(site)} ·{" "}
                {site.target === focusId
                  ? "同一路由"
                  : site.url || "运行时决定"}{" "}
                · {site.path.split("/").pop()}:{site.line}
              </button>
            </p>
          ))}
        </details>
      )}
      {mode === "pages" && page && (
        <p>
          <button onClick={() => setSource(page.evidence)}>路由依据</button>　
          <code>{page.route}</code>　{page.requests.length} 个请求调用点　
          <button onClick={() => setSource({ path: page.path, line: 1 })}>
            页面实现
          </button>
        </p>
      )}
      {count > per && (
        <footer>
          <button
            disabled={offset === 0}
            onClick={() => setOffset(offset - per)}
          >
            上一组
          </button>
          {offset + 1}–{Math.min(offset + per, count)} / {count}
          <button
            disabled={offset + per >= count}
            onClick={() => setOffset(offset + per)}
          >
            下一组
          </button>
        </footer>
      )}
      {source && (
        <section className={m.source}>
          <header>
            <strong>源码依据</strong>
            <code>
              {source.path}:{source.line}
            </code>
            <button onClick={() => setSource(undefined)}>收起</button>
          </header>
          {navMode && evidenceSites.length > 1 && (
            <div>
              {evidenceSites.map((s, i) => (
                <button
                  key={i}
                  aria-pressed={
                    source.path === s.path && source.line === s.line
                  }
                  onClick={() => setSource(s)}
                >
                  {navLabel(s)} · {s.path.split("/").pop()}:{s.line}
                </button>
              ))}
            </div>
          )}
          {preview.isPending && <p>正在读取源码…</p>}
          {preview.error && <p role="alert">{preview.error.message}</p>}
          {preview.data && (
            <pre>
              {preview.data.lines.map((l, i) => (
                <div
                  key={i}
                  data-active={preview.data.start + i === source.line}
                >
                  <span>{preview.data.start + i}</span>
                  {l}
                </div>
              ))}
            </pre>
          )}
        </section>
      )}
    </section>
  );
}
