import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { desktop } from "@/lib/api/desktop";
import { CommandRequest, Plan, type Decision } from "./AgentTask";
import { AgentTrace, type Trace } from "./AgentTrace";
import m from "./ProjectMap.module.css";

interface Status {
  started: number;
  trace?: Trace;
  plan?: string[];
  pending?: Decision;
  state: string;
  events: { at: number; message: string }[];
}
export function AgentProgress({
  runId,
  onFinish,
  compact,
  failed,
}: {
  runId: string;
  onFinish?: (state: string) => void;
  compact?: boolean;
  failed?: boolean;
}) {
  const q = useQuery({
    queryKey: ["agent-progress", runId],
    queryFn: () => desktop<Status | null>("/agents/progress/" + runId),
    enabled: !!runId,
    retry: false,
    refetchInterval: failed ? false : 1000,
    refetchOnMount: failed ? "always" : true,
    refetchIntervalInBackground: true,
  });
  const r = q.data;
  const since = useRef(Date.now());
  useEffect(() => {
    if (
      q.isSuccess &&
      ((r && r.state !== "running") ||
        (!r && Date.now() - since.current > 7000))
    )
      onFinish?.(r?.state ?? "missing");
  }, [r, q.isSuccess, onFinish, q.dataUpdatedAt]);
  if (failed)
    return r?.trace && r.state !== "running" ? (
      <AgentTrace trace={r.trace} />
    ) : null;
  if (compact)
    return (
      <>
        <details aria-label="Agent 运行进度">
          <summary>
            <span role="status">
              {r?.events.at(-1)?.message ?? "正在连接 Agent…"}
            </span>
            {r && (
              <small>
                {" "}
                · {Math.max(0, Math.floor(Date.now() / 1000 - r.started))} 秒
              </small>
            )}
          </summary>
          {r?.events.slice(-6).map((event, index) => (
            <p key={index}>{event.message}</p>
          ))}
          {q.error && <p>进度暂时不可用，正在重连…</p>}
        </details>
        {r?.trace && (
          <AgentTrace trace={r.trace} live={r.state === "running"} />
        )}
        {!!r?.plan?.length && <Plan steps={r.plan} />}
        {r?.pending && (
          <CommandRequest
            key={r.pending.id}
            runId={runId}
            request={r.pending}
            refresh={() => void q.refetch()}
          />
        )}
      </>
    );
  return (
    <section className={m.run} aria-label="Agent 运行进度">
      <strong role="status">
        {r?.events.at(-1)?.message ?? "正在连接 Agent…"}
      </strong>
      {r && (
        <>
          <small>
            已运行 {Math.max(0, Math.floor(Date.now() / 1000 - r.started))} 秒
          </small>
          <ol>
            {r.events.slice(-6).map((e, i) => (
              <li key={i}>
                +{Math.floor(e.at - r.started)}s　{e.message}
              </li>
            ))}
          </ol>
        </>
      )}
      {q.error && <small>暂时无法读取进度，正在重连。</small>}
    </section>
  );
}
