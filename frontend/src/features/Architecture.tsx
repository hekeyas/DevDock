"use client";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useWorkbench } from "@/components/WorkbenchContext";
import type { GraphTarget } from "./ProjectMap";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { select } from "d3-selection";
import { zoom, zoomIdentity } from "d3-zoom";
import { desktop } from "@/lib/api/desktop";
import s from "./Architecture.module.css";
import { FeatureMap, type Features, type FunctionalReport } from "./FeatureMap";
import { MapEditor } from "./MapEditor";

type Ref = { path: string; line: number };
type Area = {
  id: string;
  label: string;
  text: string;
  category: string;
  files: string[];
  provenance: string;
};
type Edge = {
  source: string;
  target: string;
  type: string;
  label: string;
  description: string;
  evidence: Ref[];
  confidence: string;
  provenance: string;
  flow_ids: string[];
};
type Step = Ref & {
  source_label: string;
  target_label: string;
  kind: string;
  inferred: boolean;
};
type Projection = { nodes: Area[]; links: Edge[] };
export type ArchitectureData = Projection & {
  flows: { id: string; steps: Step[] }[];
};
type Report = FunctionalReport & {
  architecture?: Projection;
};
type Site = { id: number; name: string; path: string };
type Repositories = {
  links: { source: Site; target: Site; family: string; package: string }[];
  scanned: number;
  incomplete: number;
};
type Open = (path: string, line: number) => void;

export function RepositoryView({ repo }: { repo: number }) {
  const router = useRouter();
  const result = useQuery({
    queryKey: ["map-repositories", repo],
    queryFn: ({ signal }) =>
      desktop<Repositories>("/checkouts/" + repo + "/map/repositories", {
        signal,
      }),
    retry: false,
  });
  if (result.isPending) return <p>正在读取本地仓库的依赖清单…</p>;
  if (result.error) return <p role="alert">{result.error.message}</p>;
  const { links, scanned, incomplete } = result.data;
  const repos = new Map<string, Area>();
  const dependencies = links.map(({ source, target, package: pkg }) => {
    for (const site of [source, target]) {
      const id = String(site.id);
      const node: Area = repos.get(id) ?? {
        id,
        label: site.name,
        category: "仓库",
        files: [],
        provenance: "静态",
        text: "",
      };
      if (!node.files.includes(site.path)) node.files.push(site.path);
      repos.set(id, node);
    }
    return {
      source: String(source.id),
      target: String(target.id),
      label: pkg,
      type: "依赖",
      confidence: "推断",
      provenance: "静态",
      evidence: [],
      description: "",
      flow_ids: [],
    };
  });
  return (
    <div className={s.list}>
      <p>
        检查了 {scanned} 个本地仓库，{incomplete} 个未完整读取。按 npm、Python
        包名或 Maven 的组名和构件名唯一匹配。匹配结果仅表示可能的依赖。
      </p>
      {links.length > 0 && (
        <Network
          nodes={[...repos.values()]}
          links={dependencies}
          focus
          active={String(repo)}
          pick={(id) => router.push("/local/" + id + "/map")}
        />
      )}
      {!links.length && <p>没有找到与当前仓库匹配的依赖声明。</p>}
      {links.map(({ source, target, family, package: pkg }, i) => (
        <article key={i}>
          <Link href={"/local/" + source.id + "/map"}>{source.name}</Link> →
          依赖 {family} 包 <b>{pkg}</b> →{" "}
          <Link href={"/local/" + target.id + "/map"}>{target.name}</Link>
          <small>
            {source.path} → {target.path}
          </small>
        </article>
      ))}
    </div>
  );
}

function priority(e: Edge) {
  if (e.source === e.target) return -1;
  if (e.provenance !== "静态") return 10000;
  return (e.type === "导入" ? 0 : 1000) + Math.min(999, e.evidence.length);
}

function Network({
  nodes,
  links,
  active,
  focus,
  pick,
}: {
  nodes: Area[];
  links: Edge[];
  active: string;
  focus: boolean;
  pick: (id: string) => void;
}) {
  const svg = useRef<SVGSVGElement>(null),
    layer = useRef<SVGGElement>(null);
  const marker = useId().replaceAll(":", "");
  const reset = useRef(() => {});
  const pairs = new Map<string, Edge[]>();
  const [page, setPage] = useState(0);
  const nearby = new Set<string>();
  for (const edge of [...links].sort((a, b) => priority(b) - priority(a))) {
    if (edge.source === edge.target) continue;
    if (edge.source === active) nearby.add(edge.target);
    if (edge.target === active) nearby.add(edge.source);
    const key = JSON.stringify([edge.source, edge.target]);
    if (!pairs.has(key)) pairs.set(key, []);
    pairs.get(key)!.push(edge);
  }
  const pages = Math.ceil(nearby.size / 6);
  const start = Math.min(page, Math.max(pages - 1, 0)) * 6;
  const visible = new Set([
    active,
    ...Array.from(nearby).slice(start, start + 6),
  ]);
  const items = nodes.filter((n) => !focus || visible.has(n.id));
  const others = items.filter((n) => n.id !== active);
  const cols =
    items.length <= 9
      ? 3
      : Math.max(3, Math.ceil(Math.sqrt(items.length * 1.35)) | 1);
  const rows = Math.max(3, Math.ceil(items.length / cols) | 1);
  const width = cols * 200,
    height = rows * 112;
  const slots = Array.from({ length: rows * cols }, (_, i) => ({
    x: ((i % cols) + 0.5) * 200,
    y: (Math.floor(i / cols) + 0.5) * 112,
  }));
  const center = slots.splice(Math.floor(slots.length / 2), 1)[0];
  slots.sort(
    (a, b) =>
      Math.atan2(a.y - center.y, a.x - center.x) -
      Math.atan2(b.y - center.y, b.x - center.x),
  );
  const positions = new Map([
    [active, center],
    ...others.map(
      (n, i) =>
        [n.id, slots[Math.floor((i * slots.length) / others.length)]] as const,
    ),
  ]);
  useEffect(() => {
    const el = svg.current!;
    const behavior = zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.4, 12])
      .on("zoom", (e) =>
        layer.current?.setAttribute("transform", e.transform.toString()),
      );
    const canvas = select(el).call(behavior).on("dblclick.zoom", null);
    reset.current = () => canvas.call(behavior.transform, zoomIdentity);
    reset.current();
    return () => {
      canvas.on(".zoom", null);
    };
  }, [active, focus, width, height, page]);
  return (
    <div className={s.canvas}>
      <button onClick={() => reset.current()}>复位</button>
      <svg
        ref={svg}
        viewBox={`0 0 ${width} ${height}`}
        aria-label="模块协作网络"
      >
        <defs>
          <marker
            id={marker}
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="7"
            markerHeight="7"
            orient="auto-start-reverse"
          >
            <path d="M0 0L10 5L0 10Z" fill="currentColor" />
          </marker>
        </defs>
        <g ref={layer}>
          {[...pairs.values()].map((edges, i) => {
            const { source, target } = edges[0],
              a = positions.get(source),
              b = positions.get(target);
            if (!a || !b) return null;
            const dx = b.x - a.x,
              dy = b.y - a.y,
              inset = 1 / Math.max(Math.abs(dx) / 80, Math.abs(dy) / 27);
            const reverse = pairs.has(JSON.stringify([target, source]));
            const curve = reverse ? (dx === 0 ? 36 : 22) : 0;
            const x = (a.x + b.x) / 2 - Math.sign(dy) * curve,
              y = (a.y + b.y) / 2 + Math.sign(dx) * curve;
            const selected = source === active || target === active;
            const label = [...new Set(edges.map((e) => e.label))].join(" · ");
            return (
              <g key={i} opacity={selected ? 1 : 0.32}>
                <title>{label}</title>
                <path
                  d={`M${a.x + dx * inset} ${a.y + dy * inset} Q${x} ${y} ${b.x - dx * inset} ${b.y - dy * inset}`}
                  stroke="currentColor"
                  strokeWidth={selected ? 1.8 : 1}
                  fill="none"
                  strokeDasharray={
                    edges.every((e) => e.confidence === "推断")
                      ? "5 4"
                      : undefined
                  }
                  markerEnd={`url(#${marker})`}
                />
                {selected && items.length <= 9 && (
                  <text
                    className={s.legend}
                    x={x}
                    y={y - 3 + (reverse && dx === 0 ? Math.sign(dy) * 9 : 0)}
                    textAnchor="middle"
                  >
                    {label.length > 12 ? label.slice(0, 11) + "…" : label}
                  </text>
                )}
              </g>
            );
          })}
          {items.map((n) => {
            const p = positions.get(n.id)!;
            return (
              <g
                key={n.id}
                role="button"
                tabIndex={0}
                aria-label={n.label}
                aria-pressed={n.id === active}
                className={s.node}
                transform={`translate(${p.x},${p.y})`}
                onClick={() => pick(n.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    pick(n.id);
                  }
                }}
              >
                <title>{n.label + " · " + n.files.join(", ")}</title>
                <rect x="-78" y="-25" width="156" height="50" rx="9" />
                <text textAnchor="middle" y="-3">
                  {n.label.length > 15 ? n.label.slice(0, 14) + "…" : n.label}
                </text>
                <text textAnchor="middle" y="15">
                  {n.category} · {n.files.length} 文件
                </text>
              </g>
            );
          })}
        </g>
      </svg>
      {focus && pages > 1 && (
        <div className={s.paging}>
          <button disabled={!start} onClick={() => setPage(page - 1)}>
            上一组
          </button>{" "}
          上下游 {start + 1}–{Math.min(start + 6, nearby.size)} / {nearby.size}{" "}
          <button
            disabled={start + 6 >= nearby.size}
            onClick={() => setPage(page + 1)}
          >
            下一组
          </button>
        </div>
      )}
      <small>
        显示 {items.length} / {nodes.length} 个节点 · 滚轮缩放，拖动画布 ·
        虚线表示推断
      </small>
    </div>
  );
}

export function Architecture({
  repo,
  version,
  area = "",
  data,
  features,
  open,
}: {
  repo: number;
  version: string;
  area?: string;
  data: ArchitectureData;
  features?: Features;
  open: Open;
}) {
  const client = useQueryClient();
  const { openProject } = useWorkbench();
  const { data: report, isPending } = useQuery({
    queryKey: ["map-agent-report", repo, version, area],
    queryFn: ({ signal }) =>
      desktop<Report | null>(
        "/checkouts/" +
          repo +
          "/map/agent?version=" +
          version +
          "&area=" +
          encodeURIComponent(area),
        { signal },
      ),
    retry: false,
  });
  const [editing, setEditing] = useState<{
    base: FunctionalReport;
    initialId: string;
  }>();
  const [mode, setMode] = useState("功能地图"),
    [selected, setSelected] = useState(""),
    [all, setAll] = useState(data.nodes.length <= 10),
    [staticOnly, setStatic] = useState(false),
    [flow, setFlow] = useState("");
  const projection = (!staticOnly && report?.architecture) || data;
  const { nodes, links } = projection;
  const ordered = useMemo(() => {
    const degree = new Map<string, number>();
    for (const e of links)
      if (e.source !== e.target)
        for (const id of [e.source, e.target])
          degree.set(id, (degree.get(id) ?? 0) + 1);
    return [...nodes].sort(
      (a, b) =>
        Number(b.provenance !== "静态") - Number(a.provenance !== "静态") ||
        (degree.get(b.id) ?? 0) - (degree.get(a.id) ?? 0),
    );
  }, [nodes, links]);
  const active = ordered.find((n) => n.id === selected) ?? ordered[0];
  const related = links
    .filter((e) => e.source === active.id || e.target === active.id)
    .sort((a, b) => priority(b) - priority(a));
  const index = new Map(nodes.map((n) => [n.id, n]));
  const flows = data.flows;
  const chosen = flows.find((f) => f.id === flow) ?? flows[0];
  const cite = (r: Ref, i: number) => (
    <button className={s.cite} key={i} onClick={() => open(r.path, r.line)}>
      {r.path}:{r.line}
    </button>
  );
  if (area && !report?.architecture) return null;
  return (
    <section className={s.panel}>
      <header>
        {[
          "功能地图",
          ...(!area && features?.items.length ? ["源码线索"] : []),
          "技术依赖",
          "调用链",
          "跨仓库依赖",
        ].map((v) => (
          <button key={v} aria-pressed={mode === v} onClick={() => setMode(v)}>
            {v}
          </button>
        ))}
        {report?.architecture && mode === "技术依赖" && (
          <button onClick={() => setStatic(!staticOnly)}>
            {staticOnly ? "结合功能图谱" : "仅看静态结构"}
          </button>
        )}
      </header>
      {mode === "功能地图" ? (
        report ? (
          <>
            <FeatureMap
              key="model"
              report={report}
              open={open}
              onTask={(feature, label) => {
                client.setQueryData<GraphTarget>(["graph-target", repo], {
                  feature,
                  label,
                  version,
                  revision: report.revision,
                  area,
                });
                openProject(repo);
              }}
              edit={(initialId) => setEditing({ base: report, initialId })}
            />
            {editing && (
              <MapEditor
                {...editing}
                revision={editing.base.revision}
                repo={repo}
                version={version}
                area={area}
                close={() => setEditing(undefined)}
              />
            )}
          </>
        ) : (
          <div className={s.list}>
            {isPending ? (
              "正在读取功能地图…"
            ) : (
              <>
                <strong>从用户任务读懂项目</strong>
                <p>
                  点击「生成草稿」查看主要功能和关联。可以自行修改、补充并保存。
                </p>
                {features?.items.length ? (
                  <button onClick={() => setMode("源码线索")}>
                    先查看本地源码线索 →
                  </button>
                ) : null}
              </>
            )}
          </div>
        )
      ) : mode === "源码线索" ? (
        <FeatureMap
          key="static"
          features={features}
          open={open}
          onTask={(_, label, node) => {
            if (!node) return;
            client.setQueryData<GraphTarget>(["graph-target", repo], {
              node,
              label,
              version,
            });
            openProject(repo);
          }}
        />
      ) : mode === "跨仓库依赖" ? (
        <RepositoryView repo={repo} />
      ) : mode === "调用链" ? (
        <div className={s.list}>
          {report && (
            <>
              <strong>主要使用流程</strong>
              <ol>
                {report.flow.map((step, i) => (
                  <li key={i}>
                    <b>{step.title}</b> · {step.text}
                    {step.path &&
                      step.line &&
                      cite({ path: step.path, line: step.line }, i)}
                  </li>
                ))}
              </ol>
            </>
          )}
          {chosen ? (
            <>
              <label>
                静态路径 · {flows.length} 条
                <select
                  value={chosen.id}
                  onChange={(e) => setFlow(e.target.value)}
                >
                  {flows.map(({ id, steps }) => (
                    <option key={id} value={id}>
                      {steps[0].source_label} → {steps[0].target_label} ·{" "}
                      {steps.length} 步 · {steps[0].path}:{steps[0].line}
                    </option>
                  ))}
                </select>
              </label>
              <p>
                按符号和路由追踪代表性路径，最多六步。分支按源码位置选取，实际执行顺序取决于运行条件。
              </p>
              <ol>
                {chosen.steps.map((step, i) => (
                  <li key={i}>
                    <b>{step.source_label}</b> → {step.kind}
                    {step.inferred ? "（推断）" : ""} →{" "}
                    <b>{step.target_label}</b>
                    {cite(step, i)}
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <p>未识别出可追踪的调用链。</p>
          )}
        </div>
      ) : (
        <>
          {report && !staticOnly && <p>{report.purpose.text}</p>}
          <header>
            <select
              aria-label="定位模块"
              value={active.id}
              onChange={(e) => setSelected(e.target.value)}
            >
              {ordered.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label}
                  {n.files[0] && " · " + n.files[0]}
                </option>
              ))}
            </select>
            <button onClick={() => setAll(!all)}>
              {all ? "聚焦上下游" : "显示全图"}
            </button>
            <small>
              {nodes.length} 个节点 · {links.length} 组关系
            </small>
          </header>
          <div className={s.body}>
            <Network
              key={"network:" + active.id + String(staticOnly)}
              nodes={ordered}
              links={links}
              active={active.id}
              focus={!all}
              pick={setSelected}
            />
            <aside className={s.list} key={active.id + String(staticOnly)}>
              <strong>{active.label}</strong>
              <small>
                {active.category} · {active.provenance}
              </small>
              {active.text && <p>{active.text}</p>}
              {active.files.length > 0 && (
                <details>
                  <summary>查看源码 · {active.files.length} 个文件</summary>
                  {active.files.map((path, i) => cite({ path, line: 1 }, i))}
                </details>
              )}
              {!related.length && <p>未识别出直接关联。</p>}
              {related.map((e, i) => {
                const incoming = e.target === active.id,
                  other = index.get(incoming ? e.source : e.target)!;
                return (
                  <article key={i}>
                    {e.source === e.target ? (
                      <b>模块内部</b>
                    ) : (
                      <button onClick={() => setSelected(other.id)}>
                        {incoming ? "← " : "→ "}
                        {other.label}
                      </button>
                    )}
                    <b> {e.label}</b>
                    <small>
                      {e.provenance} · {e.confidence}{" "}
                      {e.label !== e.type ? " · " + e.type : ""}
                    </small>
                    <p>{e.description}</p>
                    {e.evidence.length > 0 && (
                      <details>
                        <summary>依据 · {e.evidence.length} 处</summary>
                        {e.evidence.map(cite)}
                      </details>
                    )}
                    {e.flow_ids.length > 0 && (
                      <button
                        onClick={() => {
                          setFlow(e.flow_ids[0]);
                          setMode("调用链");
                        }}
                      >
                        追踪调用链 →
                      </button>
                    )}
                  </article>
                );
              })}
            </aside>
          </div>
        </>
      )}
    </section>
  );
}
