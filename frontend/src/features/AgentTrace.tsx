"use client";

import { useState } from "react";
import { ChevronDownIcon, PulseIcon } from "@primer/octicons-react";
import s from "./AgentTrace.module.css";

type Step = {
  kind: "source" | "model" | "tool";
  name: string;
  state: "running" | "ok" | "error" | "waiting";
  start_ms: number;
  ms: number;
  wait_ms?: number;
  count?: number;
  exit?: number;
  reason?: string;
  input_tokens?: number;
  output_tokens?: number;
};
export type Trace = {
  engine?: "codex-app-server" | "deerflow";
  model?: string | null;
  effort?: string | null;
  reused?: boolean;
  elapsed_ms: number;
  model_ms: number;
  tool_ms: number;
  wait_ms: number;
  requests: number;
  tools: number;
  metered: number;
  input_tokens: number | null;
  output_tokens: number | null;
  steps: Step[];
};
const labels: Record<string, string> = {
  plan: "制定计划",
  graph: "查询图谱",
  list_files: "列出文件",
  retrieve: "补充检索",
  search: "搜索引用",
  read_file: "读取文件",
  edit: "修改草稿",
  run: "执行命令",
  task: "委派调查",
};
const fmt = new Intl.NumberFormat("zh-CN");
function duration(ms: number) {
  if (ms < 1000) return (ms === 0 ? "<1" : ms) + " ms";
  return (ms / 1000).toFixed(1) + " s";
}
function status(step: Step) {
  if (step.state === "waiting") return "待确认";
  if (step.state === "running") return "进行中";
  if (step.reason === "denied") return "未授权";
  if (step.reason === "timeout") return "超时";
  if (step.reason === "interrupted") return "中断";
  if (step.exit !== undefined) return "退出 " + step.exit;
  if (step.state === "error") return "失败";
  if (step.count !== undefined) return step.count + " 个文件";
  return "完成";
}
const filters = { all: "全部", model: "模型", tool: "工具", error: "异常" };
type Filter = keyof typeof filters;

export function AgentTrace({
  trace,
  live = false,
}: {
  trace: Trace;
  live?: boolean;
}) {
  const [active, setActive] = useState<Filter>("all");
  const elapsed = Math.max(1, trace.elapsed_ms);
  const errors = trace.steps.filter((e) => e.state === "error").length;
  if (!trace.steps.length) return null;
  const stages = [
    ["模型", trace.model_ms, "model"],
    ["工具", trace.tool_ms, "tool"],
    ["确认", trace.wait_ms, "waiting"],
    [
      "其他",
      Math.max(
        0,
        trace.elapsed_ms - trace.model_ms - trace.tool_ms - trace.wait_ms,
      ),
      "other",
    ],
  ] as const;
  const partial = trace.requests !== trace.metered;
  return (
    <details className={s.trace}>
      <summary>
        <span className={s.title}>
          <PulseIcon size={17} />
          执行轨迹
        </span>
        <span className={s.brief}>
          {duration(trace.elapsed_ms)} · {trace.requests} 次模型请求 ·{" "}
          {trace.tools} 次工具调用
        </span>
        {errors > 0 && <span className={s.issue}>{errors} 步异常</span>}
        <ChevronDownIcon size={16} />
        <span className={s.track} aria-hidden="true">
          {stages.map(([k, ms, kind]) => (
            <i key={k} data-kind={kind} style={{ flexGrow: ms }} />
          ))}
        </span>
      </summary>
      <div className={s.body}>
        {trace.engine && (
          <div className={s.runtime}>
            <strong>
              {trace.engine === "deerflow" ? "DeerFlow" : "Codex 原生"}
            </strong>
            {trace.engine === "codex-app-server" && (
              <span>{trace.reused ? "接续上轮" : "新会话"}</span>
            )}
            {trace.model && <span>{trace.model}</span>}
            {trace.effort && <span>推理强度 {trace.effort}</span>}
          </div>
        )}
        <div className={s.legend}>
          {stages.map(([label, ms, kind]) => (
            <span key={kind} data-kind={kind}>
              {label} {ms ? duration(ms) : "0 s"}
            </span>
          ))}
        </div>
        <div className={s.tokens}>
          {trace.input_tokens !== null && trace.output_tokens !== null ? (
            <>
              输入 {fmt.format(trace.input_tokens)} · 输出{" "}
              {fmt.format(trace.output_tokens)} Token{" "}
              {partial && (
                <span>
                  （已回传 {trace.metered}/{trace.requests} 次）
                </span>
              )}
            </>
          ) : live ? (
            "等待模型回传用量"
          ) : (
            "没有可用的 Token 统计"
          )}
        </div>
        <div className={s.filters} role="group" aria-label="筛选执行步骤">
          {(Object.keys(filters) as Filter[]).map((f) => (
            <button
              key={f}
              type="button"
              aria-pressed={active === f}
              onClick={() => setActive(f)}
            >
              {filters[f]}
              {f === "error" ? " " + errors : ""}
            </button>
          ))}
        </div>
        <div className={s.steps} role="list" aria-label="执行步骤">
          {trace.steps.map((step, i) => {
            if (
              active !== "all" &&
              active !== step.kind &&
              !(active === "error" && step.state === "error")
            )
              return null;
            const name =
              step.kind === "source"
                ? "首次定位"
                : step.kind === "model"
                  ? "模型请求"
                  : (labels[step.name] ?? step.name);
            const detail =
              step.input_tokens !== undefined &&
              step.output_tokens !== undefined
                ? "输入 " +
                  fmt.format(step.input_tokens) +
                  " · 输出 " +
                  fmt.format(step.output_tokens)
                : step.wait_ms !== undefined
                  ? "含确认 " + duration(step.wait_ms)
                  : step.kind === "tool"
                    ? step.name
                    : "";
            return (
              <div
                role="listitem"
                className={s.step}
                data-kind={step.kind}
                data-state={step.state}
                key={i}
              >
                <span className={s.no}>{String(i + 1).padStart(2, "0")}</span>
                <div className={s.name}>
                  {name}
                  {detail && <small>{detail}</small>}
                </div>
                <span
                  className={s.plot}
                  title={"开始于 +" + duration(step.start_ms)}
                >
                  <i
                    style={{
                      left: (100 * step.start_ms) / elapsed + "%",
                      width: (100 * step.ms) / elapsed + "%",
                    }}
                  />
                </span>
                <span className={s.state}>{status(step)}</span>
                <span className={s.time}>{duration(step.ms)}</span>
              </div>
            );
          })}
          {!trace.steps.some(
            (step) =>
              active === "all" ||
              step.kind === active ||
              (active === "error" && step.state === "error"),
          ) && <div className={s.empty}>没有符合条件的步骤</div>}
        </div>
        <div className={s.note}>
          上方工具耗时已扣除确认等待。其他耗时包括首次定位、启动与调度。
          {errors > 0 && "异常包含非零退出和拒绝执行，请结合任务记录判断结果。"}
        </div>
      </div>
    </details>
  );
}
