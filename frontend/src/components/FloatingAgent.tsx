"use client";

import {
  useEffect,
  useRef,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";
import { ChevronDownIcon, HubotIcon } from "@primer/octicons-react";
import type { PageSkill } from "./WorkbenchContext";
import s from "./WorkbenchLayout.module.css";

interface Props {
  open: boolean;
  project: boolean;
  repository?: string;
  skill?: PageSkill;
  onOpen: () => void;
  onClose: () => void;
  onWorkbench: () => void;
  onProject?: () => void;
  children: ReactNode;
}

export function FloatingAgent({
  open,
  project,
  repository,
  skill,
  onOpen,
  onClose,
  onWorkbench,
  onProject,
  children,
}: Props) {
  const layer = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  const drag = useRef<{
    id: number;
    x: number;
    y: number;
    right: number;
    bottom: number;
  } | null>(null);

  useEffect(() => {
    const active = document.activeElement;
    if (open) {
      if (
        !wasOpen.current ||
        !panel.current?.contains(active) ||
        !active?.getClientRects().length
      )
        panel.current?.focus({ preventScroll: true });
    } else if (wasOpen.current)
      launcher.current?.focus({ preventScroll: true });
    wasOpen.current = open;
  }, [open, project]);

  function startDrag(e: PointerEvent<HTMLDivElement>) {
    if (
      !e.isPrimary ||
      e.button !== 0 ||
      !matchMedia("(min-width: 621px)").matches
    )
      return;
    const bounds = layer.current!.getBoundingClientRect(),
      rect = panel.current!.getBoundingClientRect();
    drag.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      right: bounds.right - rect.right,
      bottom: bounds.bottom - rect.bottom,
    };
    e.currentTarget.setPointerCapture(e.pointerId);
    layer.current!.dataset.dragging = "";
  }
  function move(right: number, bottom: number) {
    panel.current!.style.setProperty("--agent-right", right + "px");
    panel.current!.style.setProperty("--agent-bottom", bottom + "px");
  }
  function dragTo(e: PointerEvent<HTMLDivElement>) {
    const start = drag.current;
    if (start?.id === e.pointerId)
      move(
        start.right + start.x - e.clientX,
        start.bottom + start.y - e.clientY,
      );
  }
  function stopDrag() {
    drag.current = null;
    if (layer.current) delete layer.current.dataset.dragging;
  }
  function moveWithKeys(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Home") {
      panel.current!.style.removeProperty("--agent-right");
      panel.current!.style.removeProperty("--agent-bottom");
    } else {
      const steps: Record<string, [number, number]> = {
        ArrowLeft: [32, 0],
        ArrowRight: [-32, 0],
        ArrowUp: [0, 32],
        ArrowDown: [0, -32],
      };
      const step = steps[e.key];
      if (!step) return;
      const rect = panel.current!.getBoundingClientRect(),
        bounds = layer.current!.getBoundingClientRect();
      move(
        bounds.right - rect.right + step[0],
        bounds.bottom - rect.bottom + step[1],
      );
    }
    e.preventDefault();
  }
  return (
    <div ref={layer} className={s.layer} data-open={open || undefined}>
      <button
        type="button"
        ref={launcher}
        className={s.launcher}
        inert={open}
        aria-hidden={open}
        aria-label="打开 Agent 聊天窗"
        title="打开 Agent 聊天窗"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls="devdock-agent-window"
        onClick={onOpen}
      >
        <HubotIcon size={21} />
        <span>Agent</span>
      </button>
      <section
        id="devdock-agent-window"
        ref={panel}
        className={s.chat}
        role="dialog"
        aria-modal="false"
        aria-labelledby="devdock-agent-title"
        inert={!open}
        aria-hidden={!open}
        tabIndex={-1}
        onKeyDown={(e) => {
          if (
            e.key === "Escape" &&
            !e.defaultPrevented &&
            !(e.target as HTMLElement).closest("dialog[open]")
          ) {
            e.preventDefault();
            onClose();
          }
        }}
      >
        <header className={s.chatHead}>
          <div
            className={s.handle}
            tabIndex={0}
            role="group"
            aria-label="移动聊天窗，方向键微调，Home 键归位"
            title="拖动移动窗口，Home 键归位"
            onPointerDown={startDrag}
            onPointerMove={dragTo}
            onLostPointerCapture={stopDrag}
            onKeyDown={moveWithKeys}
          >
            <span className={s.agentMark}>
              <HubotIcon size={17} />
            </span>
            <h2 id="devdock-agent-title">
              {project ? "项目 Agent" : "工作台 Agent"}
            </h2>
          </div>
          {onProject && (
            <div role="group" aria-label="切换 Agent" className={s.modes}>
              <button
                type="button"
                aria-pressed={!project}
                onClick={onWorkbench}
              >
                工作台
              </button>
              <button type="button" aria-pressed={project} onClick={onProject}>
                项目
              </button>
            </div>
          )}
          <button
            type="button"
            className={s.minimize}
            aria-label="收起聊天窗"
            title="收起聊天窗"
            onClick={onClose}
          >
            <ChevronDownIcon size={17} />
          </button>
        </header>
        {skill && (
          <details className={s.skill} key={skill.path}>
            <summary title={skill.description}>
              {project
                ? "当前仓库 · " + (repository ?? "本地仓库")
                : "当前页面 · " + skill.title}
            </summary>
            <div>
              <p>{skill.description}</p>
              {skill.tools
                .filter((t) => t.agent === (project ? "project" : "workbench"))
                .map((t) => (
                  <span key={t.id}>{t.label}</span>
                ))}
            </div>
          </details>
        )}
        {children}
      </section>
    </div>
  );
}
