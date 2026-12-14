"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useWorkbench } from "@/components/WorkbenchContext";
import { LoadingState } from "@/components/LoadingState";
import { ArrowLeftIcon, SyncIcon } from "@primer/octicons-react";
import { desktop, useLibrary } from "@/lib/api/desktop";
import { DockFrame, Problem } from "./DockFrame";
import s from "./Dock.module.css";
import m from "./ProjectMap.module.css";

interface CodeNode {
  id: string;
  path: string;
  line: number;
  label: string;
  kind: string;
}
interface Relation {
  source: string;
  target: string;
  kind: string;
  path: string;
  line: number;
  inferred: boolean;
}
import {
  FrontendRelations,
  type PageRoute,
  type NavigationSite,
  type ModuleEdge,
  type HttpSite,
} from "./FrontendRelations";
import {
  Architecture,
  RepositoryView,
  type ArchitectureData,
} from "./Architecture";
import { ProjectAtlas } from "./ProjectAtlas";
import { MapAgentReport } from "./MapAgentReport";
import { MapOverview, type Overview } from "./MapOverview";

interface Graph {
  source_clues?: import("./FeatureMap").Features;
  architecture: ArchitectureData;
  pages: PageRoute[];
  navigation: NavigationSite[];
  module_edges: ModuleEdge[];
  global_requests: HttpSite[];
  overview: Overview;
  nodes: CodeNode[];
  edges: Relation[];
  files: number;
  languages: Record<string, number>;
  inventory: Record<string, number>;
  manifests: string[];
  entries: { path: string; name: string; command: string }[];
  invalid: string[];
  warnings?: string[];
  skipped: number;
  version: string;
}
export interface GraphTarget {
  node?: string;
  feature?: string;
  revision?: string;
  area?: string;
  version: string;
  label: string;
}
const kinds: Record<string, string> = {
  file: "文件",
  function: "函数",
  class: "类",
  route: "路由",
  endpoint: "请求目标",
};

export function ProjectMap({ id }: { id: number }) {
  const client = useQueryClient();
  const repository = useLibrary().data?.items.find((r) => r.id === id);
  const { openProject } = useWorkbench();
  const base = "/checkouts/" + id + "/map";
  const graph = useQuery({
    queryKey: ["project-map", id],
    queryFn: ({ signal }) => desktop<Graph>(base, { signal }),
    retry: false,
  });
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState("");
  const [groupId, setGroupId] = useState<string | null>(null);
  const [browseAll, setBrowseAll] = useState(false);
  const [evidence, setEvidence] = useState<{
    path: string;
    line: number;
    version: string;
  }>();
  const data = graph.data;
  const coverage = useQuery({
    queryKey: ["map-coverage", id, data?.version],
    queryFn: ({ signal }) =>
      desktop<{ files: string[]; cited: string[] }>(
        base + "/coverage?version=" + data!.version,
        { signal },
      ),
    enabled: !!data,
    retry: false,
  });
  const read = useMemo(() => new Set(coverage.data?.files), [coverage.data]);
  const index = useMemo(
    () => new Map(data?.nodes.map((n) => [n.id, n])),
    [data],
  );
  const group = data?.overview.modules.find((g) => g.id === groupId);
  const current = index.get(selected);
  const atOverview = !group && !current && !browseAll;
  function browse(moduleId: string | null, all = false) {
    setGroupId(moduleId);
    setBrowseAll(all);
    setSelected("");
    setSearch("");
    setEvidence(undefined);
    client.setQueryData(["graph-target", id], null);
  }
  const location =
    evidence?.version === data?.version && evidence ? evidence : current;
  const preview = useQuery({
    queryKey: [
      "project-map-source",
      id,
      data?.version,
      location?.path,
      location?.line,
    ],
    queryFn: ({ signal }) =>
      desktop<{ start: number; lines: string[] }>(
        base +
          "/source?" +
          new URLSearchParams({
            path: location!.path,
            line: String(location!.line),
            version: data!.version,
          }),
        { signal },
      ),
    enabled: !!location && !!data,
    retry: false,
  });
  function select(n: CodeNode) {
    const owner = data?.overview.modules.find((g) => g.files.includes(n.path));
    if (!browseAll) setGroupId(owner?.id ?? null);
    setSelected(n.id);
    setEvidence(undefined);
    client.setQueryData(["graph-target", id], null);
  }
  const needle = search.trim().toLowerCase();
  const matches =
    data?.nodes.filter((n) => {
      const inScope =
        browseAll ||
        (current ? n.path === current.path : group?.files.includes(n.path));
      return (
        inScope &&
        (current || browseAll || n.kind === "file") &&
        (n.path + " " + n.label).toLowerCase().includes(needle)
      );
    }) ?? [];
  const relations =
    data?.edges.filter(
      (e) => e.source === current?.id || e.target === current?.id,
    ) ?? [];
  function neighbors(incoming: boolean) {
    const edges = relations.filter((e) =>
      incoming ? e.target === current?.id : e.source === current?.id,
    );
    return (
      <section className={m.neighbors}>
        <h3>
          {incoming ? "上游" : "下游"} · {edges.length}
        </h3>
        {edges.length === 0 && <small>暂无关系</small>}
        {edges.map((e) => {
          const n = index.get(incoming ? e.source : e.target)!;
          return (
            <article key={JSON.stringify([n.id, e.kind])}>
              <small>
                {e.kind}
                {e.inferred ? " · 推断" : ""}
              </small>
              <button onClick={() => select(n)} title={n.path}>
                {n.label}
              </button>
              <button
                className={m.evidence}
                onClick={() =>
                  setEvidence({
                    path: e.path,
                    line: e.line,
                    version: data!.version,
                  })
                }
              >
                查看依据 · L{e.line}
              </button>
            </article>
          );
        })}
      </section>
    );
  }
  const sourcePreview = location && (
    <section className={m.source} data-source-preview>
      <header>
        <strong>源码</strong>
        <code>
          {location.path}:{location.line}
        </code>
        <Link
          href={
            "/local/" + id + "/editor?file=" + encodeURIComponent(location.path)
          }
        >
          打开编辑器
        </Link>
      </header>
      {preview.isPending && <LoadingState label="正在读取源码…" />}
      {preview.error && (
        <Problem
          message={preview.error.message}
          retry={() => void graph.refetch()}
        />
      )}
      {preview.data && (
        <pre>
          {preview.data.lines.map((line, i) => (
            <div key={i} data-active={i + preview.data.start === location.line}>
              <span>{i + preview.data.start}</span>
              {line || " "}
            </div>
          ))}
        </pre>
      )}
    </section>
  );
  return (
    <DockFrame>
      <Link className={s.back} href={"/local/" + id}>
        <ArrowLeftIcon size={14} /> {repository?.full_name ?? "仓库详情"}
      </Link>
      <div className={s.heading}>
        <h1>项目脉络图</h1>
        <button
          className={s.button}
          disabled={graph.isFetching}
          onClick={() => void graph.refetch()}
        >
          <SyncIcon
            size={14}
            className={graph.isFetching ? "is-spinning" : undefined}
          />
          {graph.isFetching ? "刷新中…" : "刷新工作区"}
        </button>
      </div>
      {graph.isPending && <LoadingState label="正在分析工作区源码…" rows={3} />}
      {graph.error && (
        <Problem
          message={graph.error.message}
          retry={() => void graph.refetch()}
        />
      )}
      {data && (
        <>
          {!atOverview && (
            <nav className={m.trail} aria-label="脉络图层级">
              <button onClick={() => browse(null)}>项目总览</button>
              {group && (
                <>
                  <span>›</span>
                  <button onClick={() => browse(group.id)}>
                    {group.label}
                  </button>
                </>
              )}
              {browseAll && <span> / 全部符号</span>}
              {current && <code>› {current.path}</code>}
            </nav>
          )}
          {atOverview &&
            data.warnings?.map((message) => (
              <p key={message} className={m.meta} role="status">
                {message}
              </p>
            ))}
          {atOverview && !data.files && (
            <p className={m.meta}>
              当前工作区没有可索引的源码，可能只有配置、文档或暂未支持的文件格式。
              {Object.keys(data.inventory ?? {}).length > 0 &&
                " 仓库中常见的文件类型有 " +
                  Object.entries(data.inventory)
                    .sort(([, a], [, b]) => b - a)
                    .slice(0, 5)
                    .map(([ext, n]) => ext + " (" + n + ")")
                    .join("、") +
                  "。"}
              {data.skipped > 0 &&
                " 有 " + data.skipped + " 个候选文件因读取或大小限制被跳过。"}
            </p>
          )}
          {atOverview && !data.files && (
            <details className={m.metadata}>
              <summary>跨仓库依赖</summary>
              <RepositoryView repo={id} />
            </details>
          )}
          {!current && !browseAll && data.files > 0 && (
            <MapAgentReport
              area={group?.id}
              key={
                "analysis:" + id + ":" + data.version + ":" + (group?.id ?? "")
              }
              id={id}
              version={data.version}
              onSource={(path, line) => {
                const node = index.get(path);
                if (node) {
                  select(node);
                  setEvidence({ path, line, version: data.version });
                }
              }}
            />
          )}
          {(atOverview || (group && !current && !browseAll)) &&
            data.architecture?.nodes.length > 0 && (
              <Architecture
                key={id + ":" + data.version + ":" + (group?.id ?? "")}
                area={group?.id}
                repo={id}
                version={data.version}
                data={data.architecture}
                features={data.source_clues}
                open={(path, line) => {
                  const n = index.get(path);
                  if (n) {
                    select(n);
                    setEvidence({ path, line, version: data.version });
                  }
                }}
              />
            )}
          {!browseAll && !current && data.files > 0 && (
            <details className={m.metadata} open={!!group || undefined}>
              <summary>
                {data.pages.length || data.global_requests.length
                  ? "目录依赖、路由与请求"
                  : "目录与模块关系"}
              </summary>
              <FrontendRelations
                key={
                  "relations:" +
                  id +
                  ":" +
                  data.version +
                  ":" +
                  (group?.id ?? "")
                }
                repo={id}
                version={data.version}
                areas={data.overview.modules}
                edges={data.module_edges}
                pages={data.pages}
                navigation={data.navigation ?? []}
                globals={data.global_requests}
                area={group}
                onArea={(k) => browse(k)}
              />
            </details>
          )}
          {!browseAll && current && data.files > 0 && (
            <div className={current ? m.atlasWithSource : undefined}>
              <ProjectAtlas
                areas={data.overview.modules}
                type={data.overview.project_type}
                area={group}
                file={current}
                nodes={index}
                edges={data.edges}
                read={read}
                onArea={(key) => browse(key)}
                onFile={(path) => {
                  const n = index.get(path);
                  if (n) select(n);
                }}
                onEvidence={(path, line) => {
                  if (!current) {
                    const n = index.get(path);
                    if (n) select(n);
                  }
                  setEvidence({ path, line, version: data.version });
                  requestAnimationFrame(() =>
                    document
                      .querySelector("[data-source-preview]")
                      ?.scrollIntoView({ block: "center" }),
                  );
                }}
              />
              {current && sourcePreview}
            </div>
          )}
          {group && !current && (
            <p className={m.meta}>
              已发现 {group.files.length} 个文件 ·{" "}
              {coverage.isError
                ? "阅读记录暂不可用"
                : coverage.isPending
                  ? "正在读取调查记录…"
                  : "提交给模型 " +
                    group.files.filter((p) => read.has(p)).length +
                    " 个 · 解读引用 " +
                    group.files.filter((p) => coverage.data?.cited.includes(p))
                      .length +
                    " 个"}
            </p>
          )}
          {atOverview && (
            <details className={m.metadata} open={!data.files || undefined}>
              <summary>静态结构与模块依赖</summary>
              <MapOverview
                overview={data.overview}
                languages={data.languages}
                onModule={(key) => browse(key)}
                onFile={(path) => {
                  const n = index.get(path);
                  if (n) select(n);
                }}
              />
            </details>
          )}
          {atOverview && data.files > 0 && (
            <button className={s.button} onClick={() => browse(null, true)}>
              搜索全部符号
            </button>
          )}
          {atOverview && (
            <details className={m.metadata}>
              <summary>分析详情</summary>
              <p className={m.meta}>
                {data.files} 个文件 · {data.nodes.length} 个节点 ·{" "}
                {data.edges.length} 条关系
              </p>
              {data.manifests.length > 0 && (
                <details className={m.meta}>
                  <summary>项目清单 · {data.manifests.length}</summary>
                  {data.manifests.map((p) => (
                    <div key={p}>
                      <code>{p}</code>
                    </div>
                  ))}
                </details>
              )}
              {data.entries.length > 0 && (
                <details className={m.meta}>
                  <summary>脚本入口 · {data.entries.length}</summary>
                  {data.entries.map((e) => (
                    <p key={e.path + ":" + e.name}>
                      <strong>{e.name}</strong> · {e.path}
                      <br />
                      <code>{e.command}</code>
                    </p>
                  ))}
                </details>
              )}
              {!!(data.skipped || data.invalid.length) && (
                <p className={m.meta}>
                  受读取范围或大小限制跳过 {data.skipped} 个文件，
                  {data.invalid.length} 个文件存在语法错误。
                </p>
              )}
            </details>
          )}
          {(current || browseAll) && (
            <div className={m.layout} data-list-only={!current || undefined}>
              <aside className={m.catalog}>
                <input
                  aria-label="搜索节点"
                  placeholder={
                    current || browseAll ? "搜索符号或路由" : "搜索模块内的文件"
                  }
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
                <small>
                  {matches.length} 个结果
                  {matches.length > 100 ? " · 显示前 100 个" : ""}
                </small>
                <div>
                  {matches.slice(0, 100).map((n) => (
                    <button
                      key={n.id}
                      aria-pressed={n.id === current?.id}
                      onClick={() => select(n)}
                    >
                      <strong>{n.label}</strong>
                      <small>
                        {kinds[n.kind]} · {n.path}:{n.line}
                      </small>
                    </button>
                  ))}
                </div>
              </aside>
              {current && (
                <section className={m.detail}>
                  <details open={browseAll || undefined}>
                    <summary>符号关系与项目 Agent</summary>
                    <div className={m.graph}>
                      {neighbors(true)}
                      <div className={m.center}>
                        <small>{kinds[current.kind]}</small>
                        <strong>{current.label}</strong>
                        <code>
                          {current.path}:{current.line}
                        </code>
                        <button
                          className={s.button}
                          onClick={() => {
                            client.setQueryData<GraphTarget>(
                              ["graph-target", id],
                              {
                                node: current.id,
                                version: data.version,
                                label: current.label,
                              },
                            );
                            openProject(id);
                          }}
                        >
                          带入项目 Agent
                        </button>
                      </div>
                      {neighbors(false)}
                    </div>
                  </details>
                  {browseAll && sourcePreview}
                </section>
              )}
            </div>
          )}
        </>
      )}
    </DockFrame>
  );
}
