import { useEffect, useState } from "react";
import { AgentProgress } from "./AgentProgress";
import { MarkGithubIcon, SparkleFillIcon } from "@primer/octicons-react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { desktop, sendDesktop } from "@/lib/api/desktop";
import { LoadingState } from "@/components/LoadingState";
import { Problem } from "./DockFrame";
import type { FunctionalReport } from "./FeatureMap";
import { MapEditor } from "./MapEditor";
import { MapReadme } from "./MapReadme";
import edit from "./MapEditor.module.css";
import m from "./ProjectMap.module.css";
import s from "./Dock.module.css";

interface Draft extends FunctionalReport {
  manual?: false;
  quick?: boolean;
  rejected: number;
  rejection_reasons: Record<string, number>;
  reconciled: number;
  elapsed_ms: number;
  timings?: { prepare_ms: number; model_ms: number; verify_ms: number };
  review?: {
    checked_actions: number;
    checked_links: number;
    added_links: number;
    removed: { id: string; reason: string }[];
  };
  reading: {
    sampled: boolean;
    available: number;
    lines: number;
    available_lines: number;
    complete_files: number;
    by_file: Record<
      string,
      { lines: number; complete: boolean; first: number }
    >;
  };
  files: string[];
  version: string;
}
type Report = Draft | (FunctionalReport & { manual: true });

export function MapAgentReport({
  id,
  version,
  area = "",
  onSource,
}: {
  id: number;
  version: string;
  area?: string;
  onSource: (path: string, line: number) => void;
}) {
  const client = useQueryClient();
  const endpoint = "/checkouts/" + id + "/map/agent";
  const key = ["map-agent-report", id, version, area];
  const stored = useQuery({
    queryKey: key,
    queryFn: ({ signal }) =>
      desktop<Report | null>(
        endpoint + "?version=" + version + "&area=" + encodeURIComponent(area),
        { signal },
      ),
    retry: false,
  });
  const storageKey = ["devdock-map-run", id, version, area].join(":");
  const [runId, setRunId] = useState("");
  const [restoreError, setRestoreError] = useState("");
  const [editor, setEditor] = useState<{
    base: FunctionalReport;
    revision: string;
  }>();
  const [saved, setSaved] = useState(false);
  const [exporting, setExporting] = useState<FunctionalReport>();
  const report = stored.data;
  const draftKey = ["map-model-draft", id, version, area];
  const draft = useQuery({
    queryKey: draftKey,
    queryFn: ({ signal }) =>
      desktop<Draft | null>(
        endpoint +
          "?draft=true&version=" +
          version +
          "&area=" +
          encodeURIComponent(area),
        { signal },
      ),
    enabled: !!report?.manual,
    retry: false,
  });
  useEffect(() => {
    setRunId(sessionStorage.getItem(storageKey) ?? "");
  }, [storageKey]);
  function finishRun() {
    sessionStorage.removeItem(storageKey);
    setRunId("");
  }
  const generate = useMutation({
    mutationFn: (mode: "generate" | "review" | "rebuild" | "quick") => {
      const run = crypto.randomUUID();
      sessionStorage.setItem(storageKey, run);
      setRunId(run);
      setRestoreError("");
      setSaved(false);
      return sendDesktop<Draft>(
        endpoint,
        {
          version,
          refresh: mode !== "generate",
          review: mode === "review",
          quick: mode === "generate" || mode === "quick",
          area,
        },
        "POST",
        run,
      );
    },
    onSuccess: async (result) => {
      finishRun();
      await client.cancelQueries({ queryKey: draftKey });
      client.setQueryData(draftKey, result);
      const latest = (await stored.refetch()).data;
      if (latest?.manual)
        setEditor({ base: result, revision: latest.revision });
      if (!area)
        void client.invalidateQueries({ queryKey: ["project-map", id] });
      void client.invalidateQueries({
        queryKey: ["map-coverage", id, version],
      });
    },
    onError: finishRun,
    retry: false,
  });
  const busy = stored.isPending || Boolean(runId) || generate.isPending;
  function citation({ path, line }: FunctionalReport["purpose"]) {
    if (!path || !line) return null;
    return (
      <button className={m.citation} onClick={() => onSource(path, line)}>
        {path}:{line}
      </button>
    );
  }
  return (
    <section className={m.agentReport} aria-label="项目 Agent 解读">
      <header>
        <div>
          <h2>
            <SparkleFillIcon size={16} />
            {area ? "区域解读" : "项目功能"}
          </h2>
          <small>
            {report
              ? `${report.manual ? "我的图谱" : "模型草稿"} · ${report.areas.length} 项功能 · ${report.connections.length} 条关联` +
                (report.manual
                  ? ""
                  : ` · ${report.review ? "复核" : "生成"} ${(report.elapsed_ms / 1000).toFixed(1)} 秒`)
              : "先根据项目源码生成主要功能和关联，再自行补充、修改并保存。"}
          </small>
        </div>
        <div className={edit.actions}>
          {report && report.areas.length > 0 && (
            <button
              className={s.button}
              disabled={busy}
              onClick={() => setExporting(report)}
            >
              <MarkGithubIcon size={15} /> 嵌入 README
            </button>
          )}
          {report?.manual && draft.data && (
            <button
              className={s.button}
              disabled={busy}
              onClick={() =>
                setEditor({ base: draft.data!, revision: report.revision })
              }
            >
              查看模型草稿
            </button>
          )}
          {(!report || report.manual) && (
            <button
              className={report ? s.button : s.primary}
              disabled={busy}
              onClick={() => generate.mutate(report ? "quick" : "generate")}
            >
              {busy && !stored.isPending
                ? "生成中…"
                : report
                  ? "生成新草稿"
                  : "生成草稿"}
            </button>
          )}
          {report && (
            <button
              className={s.primary}
              disabled={busy}
              onClick={() =>
                setEditor({ base: report, revision: report.revision })
              }
            >
              编辑图谱
            </button>
          )}
        </div>
      </header>
      {exporting && (
        <MapReadme report={exporting} close={() => setExporting(undefined)} />
      )}
      {saved && <p role="status">已保存到我的图谱</p>}
      {report?.manual && (
        <small>
          {report.stale ? "源码已变化，已隐藏旧版引用。" : ""}
          生成新草稿会保留你的手动修改。
        </small>
      )}
      {editor && (
        <MapEditor
          repo={id}
          area={area}
          version={version}
          {...editor}
          close={(done) => {
            setEditor(undefined);
            setSaved(done);
          }}
        />
      )}
      {stored.isPending && <LoadingState label="正在读取已保存的解读…" />}
      {runId && (
        <AgentProgress
          runId={runId}
          onFinish={(state) => {
            if (generate.isPending) return;
            finishRun();
            if (state === "done") {
              void stored.refetch();
              void client.invalidateQueries({ queryKey: draftKey });
              if (!area)
                void client.invalidateQueries({
                  queryKey: ["project-map", id],
                });
              void client.invalidateQueries({
                queryKey: ["map-coverage", id, version],
              });
            } else setRestoreError("上一次分析已结束，请查看结果或重新生成。");
          }}
        />
      )}
      {restoreError && <p role="status">{restoreError}</p>}
      {(generate.error || stored.error) && (
        <>
          <Problem message={(generate.error || stored.error)!.message} />
          <Link href="/settings?tab=agents">检查模型配置</Link>
        </>
      )}
      {report && !report.manual && (
        <>
          <details>
            <summary>查看解读依据与分析记录</summary>
            <p>
              复核会检查当前草稿。重新生成会替换草稿，已保存的个人图谱不受影响。
            </p>
            <div className={edit.actions}>
              <button
                className={s.button}
                disabled={busy}
                onClick={() => generate.mutate("review")}
              >
                复核并更新
              </button>
              <button
                className={s.button}
                disabled={busy}
                onClick={() => {
                  if (window.confirm("重新生成简要草稿，替换当前模型结果？"))
                    generate.mutate("quick");
                }}
              >
                重新生成草稿
              </button>
              <button
                className={s.button}
                disabled={busy}
                onClick={() => {
                  if (window.confirm("从头生成详细图谱，替换当前模型结果？"))
                    generate.mutate("rebuild");
                }}
              >
                详细生成
              </button>
            </div>
            {report.review && (
              <p>
                上次复核了 {report.review.checked_actions} 项功能和{" "}
                {report.review.checked_links} 条关联，新增{" "}
                {report.review.added_links} 条关联，移除{" "}
                {report.review.removed.length} 条。
              </p>
            )}
            {report.review?.removed.map((change) => (
              <p key={change.id}>
                {change.id} · {change.reason}
              </p>
            ))}
            <p>{report.purpose.text}</p>
            {citation(report.purpose)}
            {Boolean(report.areas?.length) && (
              <>
                <h3>已调查区域</h3>
                {report.areas.map((n, i) => (
                  <p key={i}>
                    <strong>{n.title}</strong> · {n.text} {citation(n)}
                  </p>
                ))}
              </>
            )}
            {report.flow.length > 0 && <h3>主要流程</h3>}
            <ol className={m.agentFlow}>
              {report.flow.map((step, i) => (
                <li key={i}>
                  <strong>{step.title}</strong>
                  <p>{step.text}</p>
                  {citation(step)}
                </li>
              ))}
            </ol>
            <details>
              <summary>分析记录 · 涉及 {report.files.length} 个文件</summary>
              {report.timings && (
                <p>
                  准备源码 {report.timings.prepare_ms} 毫秒 · 模型分析{" "}
                  {(report.timings.model_ms / 1000).toFixed(1)} 秒 · 核对结果{" "}
                  {report.timings.verify_ms} 毫秒
                </p>
              )}
              <p>
                已向模型提交 {report.reading.lines} /{" "}
                {report.reading.available_lines} 行非空源码 （
                {(
                  (100 * report.reading.lines) /
                  report.reading.available_lines
                ).toFixed(1)}
                %）。 其中 {report.reading.complete_files} 个文件包含全部非空行
                {report.reading.sampled &&
                  `，${report.files.length - report.reading.complete_files} 个文件仅包含片段`}
                。
              </p>
              {report.reconciled > 0 && (
                <p>
                  根据文件之间的直接引用，补齐了 {report.reconciled}{" "}
                  条关联的文件归属。
                </p>
              )}
              {report.rejected > 0 && (
                <p>
                  已略过 {report.rejected} 条候选关联（
                  {Object.entries(report.rejection_reasons)
                    .map(([reason, count]) => `${reason} ${count} 条`)
                    .join("，")}
                  ）。
                </p>
              )}
              {report.files.map((path) => (
                <button
                  className={m.citation}
                  key={path}
                  onClick={() =>
                    onSource(path, report.reading.by_file[path].first)
                  }
                >
                  {path} ·{" "}
                  {report.reading.by_file[path].complete ? "全部" : "抽样"}{" "}
                  {report.reading.by_file[path].lines} 行
                </button>
              ))}
            </details>
          </details>
        </>
      )}
    </section>
  );
}
