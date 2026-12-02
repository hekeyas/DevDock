"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CheckIcon,
  FileDirectoryIcon,
  GearIcon,
  HubotIcon,
  MarkGithubIcon,
  PencilIcon,
  ToolsIcon,
  SyncIcon,
} from "@primer/octicons-react";
import {
  desktop,
  useAccount,
  useGitHubLogout,
  useLibrary,
} from "@/lib/api/desktop";
import { LoadingState } from "@/components/LoadingState";
import { DockFrame, Problem } from "./DockFrame";
import { GitHubLogin } from "./GitHubLogin";
import { CloneLocationDialog } from "./CloneLocationDialog";
import { AgentSettings } from "./AgentSettings";
import s from "./Settings.module.css";
import d from "./Dock.module.css";

function GeneralSettings() {
  const account = useAccount(),
    logout = useGitHubLogout(),
    library = useLibrary();
  const [editing, setEditing] = useState(false);
  const tools = useQuery({
    queryKey: ["local-tools"],
    queryFn: ({ signal }) =>
      desktop<Record<"codex" | "code-server", string | null>>(
        "/settings/tools",
        { signal },
      ),
    retry: false,
  });
  return (
    <>
      <section className={s.section} id="github" aria-labelledby="github-title">
        <h2 id="github-title">
          <MarkGithubIcon size={18} />
          GitHub 账号
        </h2>
        <div className={s.row}>
          {account.isPending && <LoadingState label="正在读取账号…" />}
          {account.error && (
            <Problem
              message={account.error.message}
              retry={() => void account.refetch()}
            />
          )}
          {account.data?.login && (
            <>
              <div>
                <strong>{account.data.login}</strong>
                <small>当前连接的 GitHub 账号</small>
              </div>
              <button
                type="button"
                className={d.button}
                onClick={() => logout.mutate()}
                disabled={logout.isPending}
              >
                {logout.isPending ? "正在退出…" : "退出 GitHub"}
              </button>
            </>
          )}
          {account.data?.login === null && (
            <GitHubLogin
              inline
              disconnected={account.data.disconnected === true}
            />
          )}
          {logout.error && <Problem message={logout.error.message} />}
        </div>
      </section>
      <section className={s.section} aria-labelledby="clone-title">
        <h2 id="clone-title">
          <FileDirectoryIcon size={18} />
          默认克隆目录
        </h2>
        <div className={s.row}>
          {library.isPending && <LoadingState label="正在读取目录…" />}
          {library.error && (
            <Problem
              message={library.error.message}
              retry={() => void library.refetch()}
            />
          )}
          {library.data && (
            <>
              <div>
                <code>{library.data.root}</code>
                <small>新克隆的仓库默认存放在这里。</small>
              </div>
              <button
                type="button"
                className={d.button}
                aria-label="修改默认克隆目录"
                onClick={() => setEditing(true)}
              >
                <PencilIcon size={14} />
                修改目录
              </button>
            </>
          )}
        </div>
        {editing && library.data && (
          <CloneLocationDialog
            defaultRoot={library.data.root}
            onClose={() => setEditing(false)}
          />
        )}
      </section>
      <section className={s.section} aria-labelledby="tools-title">
        <header className={s.sectionHead}>
          <h2 id="tools-title">
            <ToolsIcon size={17} />
            本地工具
          </h2>
          <button
            type="button"
            className={s.textButton}
            disabled={tools.isFetching}
            onClick={() => void tools.refetch()}
          >
            <SyncIcon
              size={13}
              className={tools.isFetching ? "is-spinning" : undefined}
            />
            重新检测
          </button>
        </header>
        {tools.isPending && (
          <div className={s.row}>
            <LoadingState label="正在检测本机工具…" />
          </div>
        )}
        {tools.error && (
          <Problem
            message={tools.error.message}
            retry={() => void tools.refetch()}
          />
        )}
        {tools.data &&
          (["codex", "code-server"] as const).map((key) => (
            <div className={s.row} key={key}>
              <div>
                <strong>
                  {key === "codex" ? "Codex CLI" : "内嵌编辑器 · code-server"}
                </strong>
                <small>
                  <code>
                    {tools.data[key] ??
                      (key === "codex"
                        ? "用于通过本机 Codex 登录调用 Agent。"
                        : "可在项目目录执行 make install-editor 安装。")}
                  </code>
                </small>
              </div>
              <span className={s.status} data-found={Boolean(tools.data[key])}>
                {tools.data[key] && <CheckIcon size={14} />}{" "}
                {tools.data[key] ? "已找到" : "未找到"}
              </span>
            </div>
          ))}
      </section>
    </>
  );
}

export function Settings({ tab, repo }: { tab?: string; repo?: string }) {
  const agents = tab === "agents",
    projects = tab === "projects";
  return (
    <DockFrame>
      <header className={d.heading}>
        <h1>设置</h1>
      </header>
      <div className={s.settings}>
        <nav className={s.tabs} aria-label="设置分类">
          <Link
            href="/settings"
            aria-current={!agents && !projects ? "page" : undefined}
            scroll={false}
          >
            <GearIcon size={16} />
            通用
          </Link>
          <Link
            href="/settings?tab=agents"
            aria-current={agents ? "page" : undefined}
            scroll={false}
          >
            <HubotIcon size={16} />
            模型供应商
          </Link>
          <Link
            href="/settings?tab=projects"
            aria-current={projects ? "page" : undefined}
            scroll={false}
          >
            项目 Agent
          </Link>
        </nav>
        {agents || projects ? (
          <AgentSettings projects={projects} repo={repo} />
        ) : (
          <GeneralSettings />
        )}
      </div>
    </DockFrame>
  );
}
