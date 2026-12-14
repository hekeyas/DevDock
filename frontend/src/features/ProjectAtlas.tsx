"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { hierarchy, tree } from "d3-hierarchy";
import { select } from "d3-selection";
import { linkHorizontal } from "d3-shape";
import { zoom, zoomIdentity, type ZoomTransform } from "d3-zoom";
import { GraphText } from "./GraphText";
import m from "./ProjectMap.module.css";

export interface AtlasArea {
  id: string;
  label: string;
  category: string;
  files: string[];
}
export interface AtlasNode {
  id: string;
  path: string;
  label: string;
  kind: string;
  line: number;
}
export interface AtlasEdge {
  source: string;
  target: string;
  kind: string;
  line: number;
  path: string;
  inferred: boolean;
}
type Item = {
  id: string;
  label: string;
  note: string;
  x: number;
  y: number;
  open: () => void;
};
interface LayoutNode {
  children?: LayoutNode[];
}
interface LocalLink {
  target: Item;
  edge: AtlasEdge;
  incoming: boolean;
}
const W = 870,
  CW = 252,
  CH = 46,
  limit = 15;
export function ProjectAtlas({
  areas,
  type,
  area,
  file,
  nodes,
  edges,
  onArea,
  onFile,
  onEvidence,
  read,
}: {
  areas: AtlasArea[];
  type: string;
  area?: AtlasArea;
  file?: AtlasNode;
  nodes: Map<string, AtlasNode>;
  edges: AtlasEdge[];
  read: Set<string>;
  onArea: (id: string) => void;
  onFile: (path: string) => void;
  onEvidence: (path: string, line: number) => void;
}) {
  const svg = useRef<SVGSVGElement>(null),
    layer = useRef<SVGGElement>(null);
  const views = useRef(new Map<string, ZoomTransform>());
  const reset = useRef<() => void>(() => {});
  const view = file?.id || area?.id || "overview";
  const [filters, setFilters] = useState<
    Record<string, { query: string; page: number }>
  >({});
  const { query, page } = filters[view] ?? { query: "", page: 0 };
  const setQuery = (query: string) =>
    setFilters((old) => ({ ...old, [view]: { query, page: 0 } }));
  const setPage = (page: number) =>
    setFilters((old) => ({
      ...old,
      [view]: { query: old[view]?.query ?? "", page },
    }));
  const needle = query.trim().toLowerCase();
  useEffect(() => {
    const el = svg.current,
      g = layer.current;
    if (!el || !g) return;
    const behavior = zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.45, 3.2])
      .filter(
        (event) =>
          event.type === "wheel" || !event.target.closest('[role="button"]'),
      )
      .on("zoom", (e) => {
        select(g).attr("transform", e.transform.toString());
        views.current.set(view, e.transform);
      });
    const selection = select(el);
    selection.call(behavior).on("dblclick.zoom", null);
    selection.call(behavior.transform, views.current.get(view) ?? zoomIdentity);
    reset.current = () => selection.call(behavior.transform, zoomIdentity);
    return () => {
      selection.on(".zoom", null);
    };
  }, [view]);
  const relations = useMemo(() => {
    if (!file) return [];
    const result = new Map<
      string,
      { node: AtlasNode; edge: AtlasEdge; incoming: boolean }
    >();
    for (const e of edges) {
      const a = nodes.get(e.source),
        b = nodes.get(e.target);
      if (!a || !b || e.kind === "定义") continue;
      const incoming = b.path === file.path && a.path !== file.path;
      if (a.path !== file.path && !incoming) continue;
      const other = incoming ? a : b;
      if (other.path === file.path && other.kind !== "endpoint") continue;
      const target = other.kind === "endpoint" ? other : nodes.get(other.path);
      if (target)
        result.set(JSON.stringify([incoming, target.id, e.kind]), {
          node: target,
          edge: e,
          incoming,
        });
    }
    return Array.from(result.values()).sort(
      (a, b) =>
        a.edge.kind.localeCompare(b.edge.kind) || a.edge.line - b.edge.line,
    );
  }, [file, edges, nodes]);
  const items: Item[] = [],
    links: LocalLink[] = [],
    boxes: { label: string; y: number; h: number }[] = [];
  let total = 0,
    height = 0;
  if (file) {
    const filtered = relations.filter((r) =>
      (r.node.label + r.edge.kind).toLowerCase().includes(needle),
    );
    total = filtered.length;
    const rows = filtered.slice(page * limit, (page + 1) * limit);
    height = Math.max(140, rows.length * 76 + 30);
    const pos = tree<LayoutNode>().size([height - 38, 1])(
      hierarchy<LayoutNode>({ children: rows.map(() => ({})) }),
    );
    items.push({
      id: file.id,
      label: file.path.split("/").pop()!,
      note: "当前文件",
      x: 18,
      y: pos.x,
      open: () => onEvidence(file.path, file.line),
    });
    rows.forEach((r, i) => {
      const item = {
        id: r.node.id + ":" + i,
        label: r.node.label.split("/").pop() || r.node.label,
        note: r.node.kind === "endpoint" ? r.node.label : r.node.path,
        x: 580,
        y: pos.children![i].x,
        open: () =>
          r.node.kind === "endpoint"
            ? onEvidence(r.edge.path, r.edge.line)
            : onFile(r.node.path),
      };
      items.push(item);
      links.push({ target: item, edge: r.edge, incoming: r.incoming });
    });
  } else {
    const tiles = area
      ? area.files.map((path) => ({
          id: path,
          label: path.slice(area.id.length + 1) || path,
          note: read.has(path)
            ? "已提交给模型"
            : path.split(".").pop()?.toUpperCase() || "文件",
          bucket: area.label,
          open: () => onFile(path),
        }))
      : [...areas]
          .sort(
            (a, b) =>
              Number(b.category === "页面区域") -
                Number(a.category === "页面区域") ||
              a.category.localeCompare(b.category) ||
              a.id.localeCompare(b.id),
          )
          .map((g) => ({
            id: g.id,
            label: g.label,
            note:
              g.files.length +
              " 个文件 · " +
              (g.files.some((p) => read.has(p)) ? "已有阅读记录" : "待调查"),
            bucket: g.category,
            open: () => onArea(g.id),
          }));
    const filtered = tiles.filter((i) =>
      (i.id + i.label).toLowerCase().includes(needle),
    );
    total = filtered.length;
    const pageItems = filtered.slice(page * limit, (page + 1) * limit);
    for (const bucket of new Set(pageItems.map((i) => i.bucket))) {
      const group = pageItems.filter((i) => i.bucket === bucket),
        y = height;
      group.forEach((item, i) =>
        items.push({
          ...item,
          label:
            area && !item.id.startsWith(area.id + "/") ? item.id : item.label,
          x: 18 + (i % 3) * 283,
          y: y + 32 + Math.floor(i / 3) * 58,
        }),
      );
      const h = 36 + Math.ceil(group.length / 3) * 58;
      boxes.push({ label: bucket, y, h });
      height += h + 10;
    }
    height = Math.max(100, height);
  }
  const curve = linkHorizontal();
  const enter = (e: React.KeyboardEvent, fn: () => void) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fn();
    }
  };
  return (
    <section className={m.atlas} aria-label="交互项目地图">
      <header>
        <div>
          <strong>{file ? "局部关系" : area ? area.label : "项目地图"}</strong>
          <small>{file ? file.path : area ? area.id : type}</small>
        </div>
        <input
          aria-label="筛选地图"
          value={query}
          placeholder={file ? "查找关联" : "查找区域或文件"}
          onChange={(e) => {
            setQuery(e.target.value);
            setPage(0);
          }}
        />
        <button onClick={() => reset.current()}>复位</button>
      </header>
      <svg
        ref={svg}
        viewBox={`0 0 ${W} ${height + 8}`}
        aria-label={file ? "文件关系图" : "区域地图"}
        className={m.canvas}
      >
        <defs>
          <marker
            id="atlas-arrow"
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M0 0L9 5L0 10" fill="currentColor" />
          </marker>
        </defs>
        <g ref={layer}>
          {boxes.map((b) => (
            <g key={b.label}>
              <rect
                x={1}
                y={b.y + 1}
                width={W - 2}
                height={b.h}
                rx={8}
                className={m.enclosure}
              />
              <text x={18} y={b.y + 22} className={m.groupLabel}>
                {b.label}
              </text>
            </g>
          ))}
          {links.map(({ target, edge, incoming }) => {
            const start: [number, number] = [
                items[0].x + CW,
                items[0].y + CH / 2,
              ],
              end: [number, number] = [target.x, target.y + CH / 2];
            const d =
              curve({
                source: incoming ? end : start,
                target: incoming ? start : end,
              }) ?? "";
            const open = () => onEvidence(edge.path, edge.line);
            return (
              <g
                key={target.id}
                role="button"
                tabIndex={0}
                aria-label={edge.kind + " 依据 " + edge.path + ":" + edge.line}
                onClick={open}
                onKeyDown={(e) => enter(e, open)}
                className={m.edge}
              >
                <title>
                  {edge.path}:{edge.line}
                </title>
                <path d={d} stroke="transparent" strokeWidth={16} fill="none" />
                <path
                  d={d}
                  fill="none"
                  stroke="currentColor"
                  strokeDasharray={edge.inferred ? "4 3" : undefined}
                  markerEnd="url(#atlas-arrow)"
                />
                <text x={target.x - 8} y={end[1] - 7} textAnchor="end">
                  {edge.kind}
                  {edge.inferred ? " · 推断" : ""}
                </text>
              </g>
            );
          })}
          {items.map((item) => (
            <g
              role="button"
              aria-label={item.label + " " + item.note}
              tabIndex={0}
              className={m.tile}
              key={item.id}
              transform={`translate(${item.x},${item.y})`}
              onClick={item.open}
              onKeyDown={(e) => enter(e, item.open)}
            >
              <title>{item.label + " · " + item.note}</title>
              <rect width={CW} height={CH} rx={6} />
              <GraphText
                x={12}
                y={18}
                width={CW - 24}
                text={item.label}
                keepEnd
              />
              <GraphText
                x={12}
                y={35}
                width={CW - 24}
                className={m.tileMeta}
                text={item.note}
                keepEnd
              />
            </g>
          ))}
        </g>
      </svg>
      {!total && (
        <p>
          {file ? "未识别到与其他文件或接口的关系。" : "没有匹配的区域或文件。"}
        </p>
      )}
      {total > limit && (
        <footer>
          <button disabled={!page} onClick={() => setPage(page - 1)}>
            上一页
          </button>{" "}
          {page + 1} / {Math.ceil(total / limit)}{" "}
          <button
            disabled={(page + 1) * limit >= total}
            onClick={() => setPage(page + 1)}
          >
            下一页
          </button>
        </footer>
      )}
    </section>
  );
}
