"use client";

import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  type RefObject,
} from "react";
import {
  DashIcon,
  HubotIcon,
  ScreenFullIcon,
  ScreenNormalIcon,
  SidebarExpandIcon,
  VersionsIcon,
} from "@primer/octicons-react";
import type { PageSkill } from "./WorkbenchContext";
import s from "./WorkbenchLayout.module.css";

const sizeKey = "devdock.agent.dimensions";
const clamp = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value));
type Dimensions = { side?: number; width: number; height: number };
const initial: Dimensions = { width: 480, height: 640 };
type Gesture = "move" | "float" | "side";
export type AgentPlacement = "side" | "float";
interface Props {
  placement: AgentPlacement;
  focused: boolean;
  compact: boolean;
  onPlacementChange: (placement: AgentPlacement) => void;
  onFocusChange: (focused: boolean) => void;
  open: boolean;
  project: boolean;
  repository?: string;
  skill?: PageSkill;
  launcher: RefObject<HTMLButtonElement | null>;
  onClose: () => void;
  onWorkbench: () => void;
  onProject?: () => void;
  children: ReactNode;
}

export function AgentPanel({
  placement,
  focused,
  compact,
  onPlacementChange,
  onFocusChange,
  open,
  project,
  repository,
  skill,
  launcher,
  onClose,
  onWorkbench,
  onProject,
  children,
}: Props) {
  const panel = useRef<HTMLElement>(null);
  const mode = focused ? "focus" : placement;
  const [sizes, setSizes] = useState(initial);
  const [position, setPosition] = useState({ right: 20, bottom: 20 });
  const [viewport, setViewport] = useState({ width: 0, height: 0 });
  const [gesture, setGesture] = useState<Gesture>();
  const drag = useRef<{
    kind: Gesture;
    id: number;
    x: number;
    y: number;
    rect: DOMRect;
    right: number;
    bottom: number;
  } | null>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(sizeKey) ?? "null");
      if (Number.isFinite(saved?.width) && Number.isFinite(saved?.height))
        setSizes({
          width: saved.width,
          height: saved.height,
          side: Number.isFinite(saved.side) ? saved.side : undefined,
        });
    } catch {
      /* Preferences are optional. */
    }
    const stage = panel.current!.parentElement!.parentElement!;
    const observer = new ResizeObserver(([entry]) => {
      setViewport({
        width: entry.contentRect.width,
        height: entry.contentRect.height,
      });
    });
    observer.observe(stage);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!viewport.width || gesture) return;
    try {
      localStorage.setItem(sizeKey, JSON.stringify(sizes));
    } catch {
      /* Private browsing may disable storage. */
    }
  }, [sizes, viewport.width, gesture]);
  useEffect(() => {
    if (open) {
      if (
        !wasOpen.current ||
        !panel.current?.contains(document.activeElement) ||
        !document.activeElement?.getClientRects().length
      )
        panel.current?.focus({ preventScroll: true });
    } else if (wasOpen.current)
      launcher.current?.focus({ preventScroll: true });
    wasOpen.current = open;
  }, [open, project, launcher]);
  const W = viewport.width || 1200,
    H = viewport.height || 740;
  const margin = 12;
  const maxSide = Math.max(400, Math.min(900, W - 500));
  const side = clamp(sizes.side ?? Math.round(W * 0.4), 400, maxSide);
  const width = clamp(sizes.width, 400, W - 2 * margin);
  const height = clamp(sizes.height, 420, H - 2 * margin);
  const right = clamp(position.right, margin, W - width - margin);
  const bottom = clamp(position.bottom, margin, H - height - margin);
  function resize(
    kind: Gesture,
    dx: number,
    dy: number,
    box: DOMRect,
    r: number,
    b: number,
  ) {
    if (kind === "side")
      setSizes((old) => ({
        ...old,
        side: clamp(box.width - dx, 400, maxSide),
      }));
    else if (kind === "move")
      setPosition({
        right: clamp(r - dx, margin, W - width - margin),
        bottom: clamp(b - dy, margin, H - height - margin),
      });
    else
      setSizes((old) => ({
        ...old,
        width: clamp(box.width - dx, 400, W - r - margin),
        height: clamp(box.height - dy, 420, H - b - margin),
      }));
  }
  function grip(kind: Gesture) {
    return {
      onPointerDown(e: PointerEvent<HTMLDivElement>) {
        if (!e.isPrimary || e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        setGesture(kind);
        drag.current = {
          kind,
          id: e.pointerId,
          x: e.clientX,
          y: e.clientY,
          rect: panel.current!.getBoundingClientRect(),
          right,
          bottom,
        };
      },
      onPointerMove(e: PointerEvent<HTMLDivElement>) {
        const d = drag.current;
        if (d?.id === e.pointerId)
          resize(
            d.kind,
            e.clientX - d.x,
            e.clientY - d.y,
            d.rect,
            d.right,
            d.bottom,
          );
      },
      onLostPointerCapture() {
        drag.current = null;
        setGesture(undefined);
      },
      onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
        const shifts: Record<string, [number, number]> = {
          ArrowLeft: [-24, 0],
          ArrowRight: [24, 0],
          ArrowUp: [0, -24],
          ArrowDown: [0, 24],
        };
        const shift = shifts[e.key];
        if (e.key === "Home") {
          if (kind === "move") setPosition({ right: 20, bottom: 20 });
          else
            setSizes((old) =>
              kind === "side"
                ? { ...old, side: undefined }
                : { ...old, ...initial },
            );
        } else if (shift)
          resize(
            kind,
            ...shift,
            panel.current!.getBoundingClientRect(),
            right,
            bottom,
          );
        else return;
        e.preventDefault();
      },
    };
  }
  const floating = mode === "float";
  const alternate = placement === "float" ? "side" : "float";
  const placementTitle = alternate === "side" ? "停靠侧栏" : "悬浮窗口";
  const scope = project ? "项目 Agent" : "工作台 Agent";
  const context = project ? (repository ?? "本地仓库") : skill?.title;
  return (
    <div
      className={s.layer}
      data-mode={mode}
      data-open={open || undefined}
      data-gesture={gesture}
      style={mode === "side" ? { width: side } : undefined}
    >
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
        style={floating ? { width, height, right, bottom } : undefined}
        onKeyDown={(e) => {
          if (
            e.key !== "Escape" ||
            e.defaultPrevented ||
            (e.target as HTMLElement).closest("dialog[open]")
          )
            return;
          e.preventDefault();
          if (focused && !compact) onFocusChange(false);
          else onClose();
        }}
      >
        <header className={s.chatHead}>
          <div
            className={s.handle}
            {...(floating ? grip("move") : {})}
            tabIndex={floating ? 0 : undefined}
            title={floating ? "拖动标题栏，方向键微调，Home 归位" : context}
          >
            <span className={s.agentMark}>
              <HubotIcon size={20} />
            </span>
            <div>
              <h2 id="devdock-agent-title">{scope}</h2>
              {context && <span title={context}>{context}</span>}
            </div>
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
          {!compact && (
            <>
              <button
                aria-label={placementTitle}
                title={placementTitle}
                onClick={() => onPlacementChange(alternate)}
              >
                {alternate === "side" ? (
                  <SidebarExpandIcon size={18} />
                ) : (
                  <VersionsIcon size={18} />
                )}
              </button>
              <button
                aria-label={focused ? "退出专注模式" : "专注模式"}
                title={focused ? "退出专注模式" : "专注模式"}
                onClick={() => onFocusChange(!focused)}
              >
                {focused ? (
                  <ScreenNormalIcon size={18} />
                ) : (
                  <ScreenFullIcon size={18} />
                )}
              </button>
            </>
          )}
          <button aria-label="收起聊天窗" title="收起聊天窗" onClick={onClose}>
            <DashIcon size={18} />
          </button>
        </header>
        {children}
      </section>
      {open && !focused && (
        <div
          className={s.resize}
          role="separator"
          aria-orientation="vertical"
          aria-label={floating ? "调整悬浮窗大小" : "调整 Agent 侧栏宽度"}
          tabIndex={0}
          aria-valuemin={400}
          aria-valuemax={floating ? W - right - margin : maxSide}
          aria-valuenow={floating ? width : side}
          style={
            floating
              ? { right: right + width - 17, bottom: bottom + height - 17 }
              : undefined
          }
          title="拖动或按方向键调整大小，Home 恢复默认"
          {...grip(floating ? "float" : "side")}
        />
      )}
    </div>
  );
}
