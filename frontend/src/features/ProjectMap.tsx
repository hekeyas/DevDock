"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useWorkbench } from "@/components/WorkbenchContext";
import { LoadingState } from "@/components/LoadingState";
import { desktop } from "@/lib/api/desktop";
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
interface Graph {
  nodes: CodeNode[];
  edges: Relation[];
  files: number;
  languages: Record<string, number>;
  manifests: string[];
  entries: { path: string; name: string; command: string }[];
  invalid: string[];
  skipped: number;
  version: string;
}
export interface GraphTarget {
  node: string;
  version: string;
  label: string;
}
const kinds: Record<string, string> = {
  file: "文件",
  function: "函数",
  class: "类",
  route: "路由",
};

export function ProjectMap({ id }: { id: number }) {
  const client = useQueryClient();
  const { openProject } = useWorkbench();
  const base = "/checkouts/" + id + "/map";
  const graph = useQuery({
    queryKey: ["project-map", id],
    queryFn: ({ signal }) => desktop<Graph>(base, { signal }),
    retry: false,
  });
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState("");
  const [evidence, setEvidence] = useState<{
    path: string;
    line: number;
    version: string;
  }>();
  const data = graph.data;
  const index = useMemo(
    () => new Map(data?.nodes.map((n) => [n.id, n])),
    [data],
  );
  const current =
    index.get(selected) ??
    data?.nodes.find((n) => n.kind === "route") ??
    data?.nodes[0];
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
    setSelected(n.id);
    setEvidence(undefined);
    client.setQueryData(["graph-target", id], null);
  }
  const needle = search.trim().toLowerCase();
  const matches =
    data?.nodes.filter((n) =>
      (n.path + " " + n.label).toLowerCase().includes(needle),
    ) ?? [];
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
  return (
    <DockFrame>
      <Link className={s.back} href={"/local/" + id}>
        ← 仓库详情
      </Link>
      <div className={s.heading}>
        <h1>项目脉络图</h1>
        <button
          className={s.button}
          disabled={graph.isFetching}
          onClick={() => void graph.refetch()}
        >
          {graph.isFetching ? "分析中…" : "重新分析"}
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
          <p className={m.meta}>
            {Object.entries(data.languages)
              .filter(([, n]) => n)
              .map(([label, n]) => label + " " + n + " 个文件")
              .join(" · ") || "0 个源码文件"}{" "}
            · {data.nodes.length} 个节点 · {data.edges.length} 条关系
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
          {!current ? (
            <p>
              当前工作区没有可分析的 Python、JavaScript 或 TypeScript 源码。
            </p>
          ) : (
            <div className={m.layout}>
              <aside className={m.catalog}>
                <input
                  aria-label="搜索节点"
                  placeholder="搜索文件、符号或路由"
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
                      aria-pressed={n.id === current.id}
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
              <section className={m.detail}>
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
                        client.setQueryData<GraphTarget>(["graph-target", id], {
                          node: current.id,
                          version: data.version,
                          label: current.label,
                        });
                        openProject(id);
                      }}
                    >
                      带入项目 Agent
                    </button>
                  </div>
                  {neighbors(false)}
                </div>
                {location && (
                  <section className={m.source}>
                    <header>
                      <strong>源码</strong>
                      <code>
                        {location.path}:{location.line}
                      </code>
                      <Link
                        href={
                          "/local/" +
                          id +
                          "/editor?file=" +
                          encodeURIComponent(location.path)
                        }
                      >
                        打开编辑器
                      </Link>
                    </header>
                    {preview.isPending && (
                      <LoadingState label="正在读取源码…" />
                    )}
                    {preview.error && (
                      <Problem
                        message={preview.error.message}
                        retry={() => void graph.refetch()}
                      />
                    )}
                    {preview.data && (
                      <pre>
                        {preview.data.lines.map((line, i) => (
                          <div
                            key={i}
                            data-active={
                              i + preview.data.start === location.line
                            }
                          >
                            <span>{i + preview.data.start}</span>
                            {line || " "}
                          </div>
                        ))}
                      </pre>
                    )}
                  </section>
                )}
              </section>
            </div>
          )}
        </>
      )}
    </DockFrame>
  );
}
