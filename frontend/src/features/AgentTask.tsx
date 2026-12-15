import { useMutation } from "@tanstack/react-query";
import { sendDesktop } from "@/lib/api/desktop";
import s from "./AgentTask.module.css";

type Command = {
  command: string;
  directory: string;
};
export type Decision = Command & { id: string; expires: number };
export type TaskContext = {
  map?: {
    source: string;
    stale: boolean;
    tasks: { title: string; id: string }[];
    links: { source: string; target: string; label: string }[];
  };
  task?: {
    plan: string[];
    lookups: { query: string; tasks: string[] }[];
    commands: (Command & {
      ok: boolean;
      exit: number | null;
      error?: string;
      timeout: boolean;
      seconds: number;
      omitted: number;
    })[];
    declined: boolean;
    current: boolean;
    sandbox: string | null;
  };
};

export function CommandRequest({
  runId,
  request,
  refresh,
}: {
  runId: string;
  request: Decision;
  refresh: () => void;
}) {
  const decide = useMutation({
    mutationFn: (choice: "once" | "task" | "deny") =>
      sendDesktop("/agents/progress/" + runId + "/decision", {
        token: request.id,
        choice,
      }),
    onSettled: refresh,
    retry: false,
  });
  const seconds = Math.ceil(request.expires - Date.now() / 1000);
  return (
    <section aria-label="命令确认" className={s.request}>
      <strong role="status">允许在离线副本中执行吗？</strong>
      <div className={s.code} dir="ltr">
        {request.directory !== "." && <div>目录 · {request.directory}</div>}
        <code>{request.command}</code>
      </div>
      <div>
        副本包含当前草稿，命令输出会发给所选模型。允许本轮后，后续命令将自动执行，整轮最多
        5 次。
      </div>
      <div className={s.actions}>
        <button
          disabled={decide.isPending || decide.isSuccess}
          onClick={() => decide.mutate("once")}
        >
          仅这一次
        </button>
        <button
          disabled={decide.isPending || decide.isSuccess}
          onClick={() => decide.mutate("task")}
        >
          允许本轮
        </button>
        <button
          disabled={decide.isPending || decide.isSuccess}
          onClick={() => decide.mutate("deny")}
        >
          跳过本轮命令
        </button>
        {seconds > 0 && <span>{seconds} 秒后跳过</span>}
      </div>
      {decide.error && <div role="alert">{decide.error.message}</div>}
    </section>
  );
}

export function Plan({ steps }: { steps: string[] }) {
  return (
    <ol className={s.steps}>
      {steps.map((step, index) => (
        <li key={index}>
          {step.replace(/^\s*\d+(?:\.(?!\d)|[)）、．])\s*/, "")}
        </li>
      ))}
    </ol>
  );
}

export function AgentTaskReport({
  context: { task, map },
  changed,
}: {
  context: TaskContext;
  changed: boolean;
}) {
  if (!task) return null;
  const last = task.commands.at(-1);
  const matched = !!map?.tasks.length;
  if (
    !matched &&
    !task.plan.length &&
    !task.lookups.length &&
    !last &&
    !changed &&
    !task.declined
  )
    return null;
  const outcome = task.declined
    ? last
      ? "已跳过后续命令"
      : "已跳过命令"
    : last?.error
      ? "命令未能启动"
      : last && !task.current
        ? "草稿有更新，尚未重验"
        : last?.timeout
          ? "命令超时"
          : last
            ? last.ok
              ? "最后一次命令成功"
              : "最后一次命令失败"
            : changed
              ? task.sandbox
                ? "尚未运行验证命令"
                : "缺少隔离环境，未运行命令"
              : "";
  return (
    <details className={s.report}>
      <summary>
        {task.plan.length ? "任务记录" : "图谱线索"}
        {matched && " · " + map.tasks.length + " 个相关功能"}
        {task.commands.length > 0 && " · " + task.commands.length + " 次执行"}
        {outcome && (
          <span
            className={
              task.current && last?.ok && !task.declined ? s.ok : s.warn
            }
          >
            {" "}
            · {outcome}
          </span>
        )}
      </summary>
      {task.plan.length > 0 && <Plan steps={task.plan} />}
      {matched && (
        <>
          <div>
            {map.source} · {map.tasks.map((t) => t.title).join("、")}
          </div>
          {map.stale && (
            <div className={s.warn}>图谱已过期，仅参考功能描述。</div>
          )}
          {map.links.map((edge, index) => (
            <div key={index}>
              {edge.source} → {edge.target} · {edge.label}
            </div>
          ))}
        </>
      )}
      {task.lookups.map((lookup, index) => (
        <div key={index}>
          查询「{lookup.query}」 · {lookup.tasks.join("、") || "未匹配功能"}
        </div>
      ))}
      {task.commands.map((cmd, index) => (
        <div className={s.code} key={index}>
          <div className={cmd.ok ? s.ok : s.warn}>
            离线副本{cmd.directory !== "." && " · " + cmd.directory} ·{" "}
            {cmd.error ?? (cmd.timeout ? "超时" : "退出码 " + cmd.exit)} ·{" "}
            {cmd.seconds} 秒
            {cmd.omitted > 0 && " · 省略 " + cmd.omitted + " 个文件"}
          </div>
          <code dir="ltr">{cmd.command}</code>
        </div>
      ))}
    </details>
  );
}
