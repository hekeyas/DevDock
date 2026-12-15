"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LoadingState } from "@/components/LoadingState";
import {
  ArrowLeftIcon,
  ArrowDownIcon,
  CodeIcon,
  CopyIcon,
  WorkflowIcon,
  RocketIcon,
  FileDirectoryOpenFillIcon,
  FileDiffIcon,
  HubotIcon,
  HistoryIcon,
  LinkExternalIcon,
  SyncIcon,
} from "@primer/octicons-react";
import {
  desktop,
  type Checkout,
  type GitState,
  useAccount,
  useFileChanges,
  useLibrary,
  visibility,
  working,
} from "@/lib/api/desktop";
import { DockFrame, Problem } from "./DockFrame";
import { CloneLocationDialog } from "./CloneLocationDialog";
import { LinkPending } from "@/components/LinkPending";
import { useWorkbench } from "@/components/WorkbenchContext";
import s from "./Dock.module.css";

import { Deployment } from "./Deployment";
import { BranchSwitcher } from "./BranchSwitcher";
import { CommitGraph } from "./CommitGraph";
import { WorktreeChanges } from "./WorktreeChanges";

export function LocalRepo({ id }: { id: number }) {
  const { openProject } = useWorkbench();
  const client = useQueryClient();
  const library = useLibrary();
  const signedOut = useAccount().data?.login === null;
  const [retrying, setRetrying] = useState(false);
  const base = "/checkouts/" + id;
  const key = ["checkout", id];
  const detail = useQuery({
    queryKey: key,
    queryFn: () =>
      desktop<{
        checkout: Checkout;
        state: GitState | null;
        local_error: string | null;
        can_reclone: boolean;
      }>(base),
    refetchInterval: (q) =>
      q.state.data && working(q.state.data.checkout) ? 1000 : false,
    refetchOnMount: "always",
    retry: false,
  });
  const row = detail.data?.checkout;
  const state = detail.data?.state;
  const view = useSearchParams().get("view");
  const tab = view === "history" || view === "deploy" ? view : "changes";
  function setTab(next: "changes" | "history" | "deploy") {
    const url = new URL(window.location.href);
    if (next === "changes") url.searchParams.delete("view");
    else url.searchParams.set("view", next);
    window.history.replaceState(null, "", url);
  }
  useEffect(() => {
    const select = (event: Event) => {
      const view = (event as CustomEvent).detail;
      if (view === "history" || view === "changes" || view === "deploy")
        setTab(view);
    };
    window.addEventListener("devdock-git-view", select);
    return () => window.removeEventListener("devdock-git-view", select);
  }, []);
  const changes = useFileChanges(
    id,
    Boolean(state) && tab === "changes",
    state ?? undefined,
  );
  const files = changes.data ?? state;
  const action = useMutation({
    mutationFn: async (what: "copy" | "open" | "pull") => {
      if (what === "copy") {
        try {
          await navigator.clipboard.writeText(row!.directory);
        } catch {
          throw new Error("请选中页面上的本地路径并复制。");
        }
        return "已复制本地路径。";
      }
      if (what === "open") {
        await desktop(base + "/open", { method: "POST" });
        return "已打开本地目录。";
      }
      return (
        await desktop<{ message: string }>(base + "/pull", { method: "POST" })
      ).message;
    },
    onSuccess: async (_, what) => {
      if (what === "pull") {
        await Promise.all([
          client.invalidateQueries({ queryKey: key }),
          client.invalidateQueries({ queryKey: ["checkouts"] }),
        ]);
      }
    },
  });
  const pendingAction = action.isPending ? action.variables : null;
  useEffect(() => {
    if (row?.status === "ready" || row?.status === "failed")
      void client.invalidateQueries({ queryKey: ["checkouts"] });
  }, [client, row?.status]);
  return (
    <DockFrame>
      {retrying && row && library.data && !signedOut && (
        <CloneLocationDialog
          repo={row}
          defaultRoot={library.data.root}
          onClose={() => setRetrying(false)}
        />
      )}
      <Link href="/local" className={s.back}>
        <ArrowLeftIcon size={14} /> 本地仓库
      </Link>
      {detail.isPending && <LoadingState label="正在读取本地仓库…" rows={3} />}
      {detail.error && (
        <Problem
          message={detail.error.message}
          retry={() => void detail.refetch()}
        />
      )}
      {row && (
        <>
          <div className={s.heading}>
            <div>
              <div className={s.titleLine}>
                <h1>{row.full_name}</h1>
                <span className={s.badge}>{visibility(row.visibility)}</span>
              </div>
              {row.full_name.includes("/") && (
                <a
                  className={s.external}
                  href={"https://github.com/" + row.full_name}
                  target="_blank"
                  rel="noreferrer"
                >
                  在 GitHub 查看 <LinkExternalIcon size={13} />
                </a>
              )}
            </div>
            {state && (
              <button
                className={s.button}
                disabled={detail.isFetching}
                onClick={() => void detail.refetch()}
              >
                <SyncIcon
                  size={15}
                  className={detail.isFetching ? "is-spinning" : undefined}
                />
                {detail.isFetching ? "正在刷新" : "刷新状态"}
              </button>
            )}
          </div>
          <section className={s.location} aria-label="本地保存位置">
            <div className={s.pathBar}>
              <FileDirectoryOpenFillIcon size={16} />
              <code>{row.directory}</code>
              {state && (
                <>
                  {" "}
                  <button
                    disabled={action.isPending}
                    title="打开文件夹"
                    aria-label="打开文件夹"
                    onClick={() => action.mutate("open")}
                  >
                    {pendingAction === "open" ? (
                      <SyncIcon size={14} className="is-spinning" />
                    ) : (
                      <FileDirectoryOpenFillIcon size={14} />
                    )}
                  </button>
                  <button
                    disabled={action.isPending}
                    title="复制路径"
                    aria-label="复制路径"
                    onClick={() => action.mutate("copy")}
                  >
                    {pendingAction === "copy" ? (
                      <SyncIcon size={14} className="is-spinning" />
                    ) : (
                      <CopyIcon size={14} />
                    )}
                  </button>
                </>
              )}
            </div>
            {state && (
              <div className={s.actions}>
                <Link className={s.primary} href={"/local/" + id + "/editor"}>
                  <CodeIcon size={15} /> 打开编辑器
                  <LinkPending />
                </Link>
                <Link className={s.button} href={"/local/" + id + "/map"}>
                  <WorkflowIcon size={15} /> 项目脉络图
                  <LinkPending />
                </Link>
                <button
                  type="button"
                  className={s.button}
                  aria-haspopup="dialog"
                  onClick={() => openProject(id)}
                >
                  <HubotIcon size={15} /> 项目 Agent
                </button>
                <Link
                  className={s.button}
                  href={"/settings?tab=projects&repo=" + id}
                >
                  项目指引与记忆
                </Link>
              </div>
            )}
          </section>
          {detail.data?.local_error && (
            <div className={s.problem} role="alert">
              {detail.data.local_error}
              {detail.data.can_reclone && signedOut ? (
                <Link className={s.button} href="/">
                  登录后重新克隆
                </Link>
              ) : detail.data.can_reclone ? (
                <button
                  className={s.button}
                  disabled={action.isPending || !library.data}
                  onClick={() => setRetrying(true)}
                >
                  <SyncIcon size={14} /> 重新克隆
                </button>
              ) : (
                <button
                  className={s.button}
                  disabled={detail.isFetching}
                  onClick={() => void detail.refetch()}
                >
                  <SyncIcon
                    size={14}
                    className={detail.isFetching ? "is-spinning" : undefined}
                  />
                  {detail.isFetching ? "正在检查" : "重新检查"}
                </button>
              )}
            </div>
          )}
          {working(row) && (
            <section className={s.transfer} aria-label="克隆进度">
              <h2>{row.status === "queued" ? "克隆已排队" : "正在克隆仓库"}</h2>
              {row.percent === null ? (
                <LoadingState label={row.message} />
              ) : (
                <>
                  <p>
                    {row.message} · {row.percent}%
                  </p>
                  <progress
                    aria-label={row.message}
                    max="100"
                    value={row.percent}
                  />
                </>
              )}
            </section>
          )}
          {row.status === "failed" && (
            <div className={s.problem} role="alert">
              {row.message}
              {signedOut ? (
                <Link className={s.button} href="/">
                  登录后重试
                </Link>
              ) : (
                <button
                  className={s.button}
                  disabled={action.isPending || !library.data}
                  onClick={() => setRetrying(true)}
                >
                  <SyncIcon size={14} /> 重试克隆
                </button>
              )}
            </div>
          )}
        </>
      )}
      {action.error && <Problem message={action.error.message} />}
      {action.data && (
        <p role="status" className={s.notice}>
          {action.data}
        </p>
      )}
      {state && (
        <>
          <BranchSwitcher id={id} state={state} disabled={action.isPending}>
            {row?.full_name.includes("/") &&
              (signedOut ? (
                <Link className={s.button} href="/">
                  登录后拉取
                </Link>
              ) : (
                <button
                  className={s.button}
                  disabled={action.isPending || state.detached}
                  onClick={() => action.mutate("pull")}
                >
                  {pendingAction === "pull" ? (
                    <SyncIcon size={15} className="is-spinning" />
                  ) : (
                    <ArrowDownIcon size={15} />
                  )}
                  {pendingAction === "pull" ? "正在拉取" : "拉取更新"}
                </button>
              ))}
          </BranchSwitcher>
          <div className={s.tabs} aria-label="仓库视图">
            <button
              className={tab === "changes" ? s.selected : undefined}
              aria-pressed={tab === "changes"}
              onClick={() => setTab("changes")}
            >
              <FileDiffIcon size={16} />
              本地更改{" "}
              <span className={s.count}>{files?.change_count ?? 0}</span>
            </button>
            <button
              className={tab === "history" ? s.selected : undefined}
              aria-pressed={tab === "history"}
              onClick={() => setTab("history")}
            >
              <HistoryIcon size={16} />
              提交历史
            </button>
            <button
              className={tab === "deploy" ? s.selected : undefined}
              aria-pressed={tab === "deploy"}
              onClick={() => setTab("deploy")}
            >
              <RocketIcon size={16} /> AI 部署
            </button>
          </div>
          {tab === "deploy" ? (
            <Deployment key={id} id={id} head={state.head_sha} />
          ) : tab === "changes" ? (
            <>
              {changes.error && (
                <Problem
                  message={changes.error.message}
                  retry={() => void changes.refetch()}
                />
              )}
              {files && <WorktreeChanges id={id} data={files} />}
            </>
          ) : (
            <CommitGraph state={state} />
          )}
        </>
      )}
    </DockFrame>
  );
}
