"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeftIcon,
  CodeIcon,
  FileDiffIcon,
  HubotIcon,
  SyncIcon,
} from "@primer/octicons-react";
import { LoadingState } from "@/components/LoadingState";
import { useWorkbench } from "@/components/WorkbenchContext";
import { LinkPending } from "@/components/LinkPending";
import { desktop, useFileChanges } from "@/lib/api/desktop";
import { WorktreeChanges } from "./WorktreeChanges";
import { Problem } from "./DockFrame";
import s from "./LocalEditor.module.css";

interface EditorSession {
  full_name: string;
  url: string;
  desktop?: boolean;
}

function Workbench({ session }: { session: EditorSession }) {
  const [loaded, setLoaded] = useState(false);
  if (session.desktop) {
    return (
      <div className={s.centered}>
        <div className={s.error}>
          <h2>在 VS Code 中编辑</h2>
          <p>Windows 版使用桌面编辑器。保存后可在工作台查看更改、审阅补丁。</p>
          <a className={s.button} href={session.url}>
            <CodeIcon size={16} /> 打开 VS Code
          </a>
        </div>
      </div>
    );
  }
  return (
    <>
      {!loaded && (
        <div className={s.overlay}>
          <LoadingState label="正在载入编辑器工作区…" />
        </div>
      )}
      <iframe
        className={s.frame}
        title={session.full_name + " 项目编辑器"}
        src={session.url}
        referrerPolicy="no-referrer"
        allow="clipboard-read; clipboard-write; fullscreen"
        onLoad={() => setLoaded(true)}
      />
    </>
  );
}

export function LocalEditor({
  id,
  initialFile,
  sourceView = false,
}: {
  id: number;
  initialFile?: string;
  sourceView?: boolean;
}) {
  const { openProject } = useWorkbench();
  const [showChanges, setShowChanges] = useState<boolean | null>(
    sourceView ? false : null,
  );
  useEffect(() => {
    if (sourceView) setShowChanges(false);
    else if (initialFile) setShowChanges(true);
  }, [sourceView, initialFile]);
  useEffect(() => {
    const reveal = () => setShowChanges(true);
    window.addEventListener("devdock-git-view", reveal);
    return () => window.removeEventListener("devdock-git-view", reveal);
  }, []);
  const changes = useFileChanges(id);
  const open =
    showChanges ?? Boolean(initialFile || changes.data?.change_count);
  const session = useQuery({
    queryKey: ["editor-session", id, initialFile],
    queryFn: () =>
      desktop<EditorSession>(
        "/checkouts/" +
          id +
          "/editor" +
          (initialFile ? "?file=" + encodeURIComponent(initialFile) : ""),
        {
          method: "POST",
        },
      ),
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    refetchOnMount: "always",
  });
  return (
    <main id="main" className={s.editor} aria-label="项目编辑器">
      <div className={s.toolbar}>
        <Link
          href={"/local/" + id}
          className={s.back}
          aria-label="返回仓库"
          title="返回仓库"
        >
          <ArrowLeftIcon size={16} />{" "}
          <span className={s.toolbarLabel}>返回仓库</span>
          <LinkPending />
        </Link>
        <h1 className={s.title}>
          <CodeIcon size={16} />
          <span>{session.data?.full_name ?? "项目编辑器"}</span>
        </h1>
        <button
          type="button"
          className={s.button}
          onClick={() => openProject(id)}
          aria-label="项目 Agent"
          aria-haspopup="dialog"
        >
          <HubotIcon size={15} /> <span className={s.toolbarLabel}>Agent</span>
        </button>
        <button
          type="button"
          className={s.button}
          aria-pressed={open}
          aria-label="工作区更改"
          title="工作区更改"
          onClick={() => setShowChanges(!open)}
        >
          <FileDiffIcon size={15} />{" "}
          <span className={s.toolbarLabel}>更改</span>
          {changes.data ? " · " + changes.data.change_count : ""}
        </button>
        {session.isSuccess && !session.data.desktop && (
          <button
            type="button"
            className={s.button}
            onClick={() => void session.refetch()}
            disabled={session.isFetching}
            aria-label="重新连接"
            title="重新连接"
          >
            <SyncIcon size={14} />{" "}
            <span className={s.toolbarLabel}>重新连接</span>
          </button>
        )}
      </div>
      <div className={s.workspace}>
        <div className={s.ide}>
          {session.isFetching || session.isPending ? (
            <div className={s.centered}>
              <LoadingState label="正在连接本地编辑器…" />
            </div>
          ) : session.isError ? (
            <div className={s.centered}>
              <div className={s.error} role="alert">
                <h2>无法打开编辑器</h2>
                <p>{session.error.message}</p>
                <button
                  className={s.button}
                  type="button"
                  onClick={() => void session.refetch()}
                >
                  <SyncIcon size={14} /> 重试
                </button>
              </div>
            </div>
          ) : (
            <Workbench session={session.data} />
          )}
        </div>
        {open && (
          <aside className={s.changes} aria-label="编辑器工作区更改">
            <div className={s.changeHead}>
              <strong>工作区更改</strong>
              <button
                className={s.button}
                type="button"
                onClick={() => setShowChanges(false)}
              >
                收起
              </button>
            </div>
            {changes.isPending && <LoadingState label="正在读取工作区…" />}
            {changes.error && (
              <Problem
                message={changes.error.message}
                retry={() => void changes.refetch()}
              />
            )}
            {changes.data && (
              <WorktreeChanges
                key={initialFile}
                id={id}
                data={changes.data}
                editor
                initialFile={initialFile}
              />
            )}
          </aside>
        )}
      </div>
    </main>
  );
}
