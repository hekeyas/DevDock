"use client";

import type { RefObject } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  GearIcon,
  HubotIcon,
  MarkGithubIcon,
  ScreenFullIcon,
  ScreenNormalIcon,
  WorkflowIcon,
} from "@primer/octicons-react";
import { useAccount, useGitHubSessionSync } from "@/lib/api/desktop";
import { useWorkbench } from "./WorkbenchContext";
import { LinkPending } from "./LinkPending";
import { QuickJump } from "./QuickJump";
import s from "./AppHeader.module.css";

export function AppHeader({
  launcher,
  agentOpen,
  agentFocused,
  toggleAgent,
}: {
  launcher: RefObject<HTMLButtonElement | null>;
  agentOpen: boolean;
  agentFocused: boolean;
  toggleAgent: () => void;
}) {
  const path = usePathname();
  const { focus, toggleFocus, revealDocument } = useWorkbench();
  const account = useAccount();
  useGitHubSessionSync();
  const name =
    account.data?.login || (account.isPending ? "连接中…" : "GitHub 账号");
  return (
    <header className={s.header}>
      <div className={s.bar}>
        <Link href="/" className={s.brand} onNavigate={revealDocument}>
          <span className={s.mark}>
            <WorkflowIcon size={23} />
          </span>
          DevDock
          <LinkPending />
        </Link>
        <QuickJump />
        <button
          ref={launcher}
          type="button"
          className={s.agent}
          aria-haspopup="dialog"
          aria-expanded={agentOpen}
          aria-controls="devdock-agent-window"
          onClick={toggleAgent}
          title={agentOpen ? "收起 Agent 聊天窗" : "打开 Agent 聊天窗"}
          aria-label={agentOpen ? "收起 Agent 聊天窗" : "打开 Agent 聊天窗"}
        >
          <HubotIcon size={17} />
          <span>Agent</span>
        </button>
        <Link
          href="/settings"
          onNavigate={revealDocument}
          className={s.settings}
          aria-label="设置"
          aria-current={path === "/settings" ? "page" : undefined}
        >
          <GearIcon size={16} />
          <span>设置</span>
          <LinkPending />
        </Link>
        <div className={s.controls}>
          {!agentFocused && (
            <button
              type="button"
              aria-label={focus ? "还原布局" : "最大化当前内容"}
              title={focus ? "还原布局" : "最大化当前内容"}
              aria-pressed={focus}
              onClick={toggleFocus}
            >
              {focus ? (
                <ScreenNormalIcon size={16} />
              ) : (
                <ScreenFullIcon size={16} />
              )}
            </button>
          )}
        </div>
        <div className={s.account}>
          <Link
            href="/settings#github"
            onNavigate={revealDocument}
            className={s.accountButton}
            title={name}
            aria-label={"GitHub 账号设置，" + name}
          >
            <MarkGithubIcon size={16} />
            <span>{name}</span>
            <LinkPending />
          </Link>
        </div>
      </div>
    </header>
  );
}
