import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { desktop } from "@/lib/api/desktop";
import m from "./ProjectMap.module.css";

interface Status {
  started: number;
  state: string;
  events: { at: number; message: string }[];
}
export function AgentProgress({
  runId,
  onFinish,
}: {
  runId: string;
  onFinish?: (state: string) => void;
}) {
  const q = useQuery({
    queryKey: ["agent-progress", runId],
    queryFn: () => desktop<Status | null>("/agents/progress/" + runId),
    enabled: !!runId,
    retry: false,
    refetchInterval: 1000,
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
