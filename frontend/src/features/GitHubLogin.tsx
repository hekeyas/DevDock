"use client";

import { useEffect } from "react";
import {
  MarkGithubIcon,
  LinkExternalIcon,
  SyncIcon,
} from "@primer/octicons-react";
import {
  useIsFetching,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { LoadingState } from "@/components/LoadingState";
import { desktop, type Account, type LoginFlow } from "@/lib/api/desktop";
import { Problem } from "./DockFrame";
import s from "./Dock.module.css";

export function GitHubLogin({
  disconnected,
  inline = false,
}: {
  disconnected: boolean;
  inline?: boolean;
}) {
  const client = useQueryClient();
  const key = ["github-device-login"];
  const checkingAccount = useIsFetching({ queryKey: ["github-account"] }) > 0;
  const flow = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => desktop<LoginFlow>("/auth/status", { signal }),
    refetchInterval: (q) => (q.state.data?.phase === "waiting" ? 1000 : false),
    retry: false,
  });
  const action = useMutation({
    onMutate: () => client.cancelQueries({ queryKey: key }),
    mutationFn: (route: "start" | "cancel") =>
      desktop<LoginFlow>("/auth/" + route, { method: "POST" }),
    onSuccess: (data) => client.setQueryData(key, data),
  });
  const phase = flow.data?.phase;
  const reconnect = useMutation({
    mutationFn: () => desktop<Account>("/auth/reconnect", { method: "POST" }),
    onSuccess: async (account) => {
      await client.cancelQueries({ queryKey: ["github-account"] });
      client.setQueryData(["github-account"], account);
    },
  });
  useEffect(() => {
    if (phase === "complete")
      void client.invalidateQueries({ queryKey: ["github-account"] });
  }, [client, phase]);
  return (
    <div className={inline ? s.inlineLogin : s.login}>
      {!inline && (
        <>
          <MarkGithubIcon size={36} />
          <h2>连接 GitHub</h2>
        </>
      )}
      {flow.isPending ? (
        <LoadingState label="正在读取授权状态…" />
      ) : phase === "complete" && checkingAccount ? (
        <LoadingState label="授权已完成，正在读取 GitHub 账号…" />
      ) : phase === "waiting" ? (
        <>
          <p>在 GitHub 授权页输入设备码，完成后回到此页。</p>
          {flow.data?.code ? (
            <>
              <output aria-label="GitHub 设备码" className={s.deviceCode}>
                {flow.data.code}
              </output>
              <a
                className={s.primary}
                href={flow.data.url}
                target="_blank"
                rel="noreferrer"
              >
                打开 GitHub 授权页 <LinkExternalIcon size={14} />
              </a>
              <LoadingState label="等待 GitHub 确认授权…" />
            </>
          ) : (
            <LoadingState label="正在获取设备码…" />
          )}
          <button
            className={s.linkButton}
            onClick={() => action.mutate("cancel")}
            disabled={action.isPending}
          >
            {action.isPending ? "正在取消…" : "取消登录"}
          </button>
        </>
      ) : (
        <>
          <p>登录后即可浏览个人仓库，以及账号有权访问的组织和协作仓库。</p>
          <button
            className={s.primary}
            onClick={() => action.mutate("start")}
            disabled={action.isPending || reconnect.isPending}
          >
            {action.isPending ? (
              <SyncIcon size={16} className="is-spinning" />
            ) : (
              <MarkGithubIcon size={16} />
            )}
            登录 GitHub
          </button>
          {disconnected && (
            <button
              type="button"
              className={s.linkButton}
              onClick={() => reconnect.mutate()}
              disabled={action.isPending || reconnect.isPending}
            >
              {reconnect.isPending ? "正在连接…" : "使用本机 GitHub CLI 账号"}
            </button>
          )}
        </>
      )}
      {flow.data?.message && <p role="alert">{flow.data.message}</p>}
      {flow.error && (
        <Problem
          message={flow.error.message}
          retry={() => void flow.refetch()}
        />
      )}
      {action.error && <Problem message={action.error.message} />}
      {reconnect.error && <Problem message={reconnect.error.message} />}
    </div>
  );
}
