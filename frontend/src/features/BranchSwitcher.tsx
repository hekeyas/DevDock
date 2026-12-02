"use client";

import { useRef, useState, type PointerEvent, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { GitBranchIcon, CloudIcon, SyncIcon } from "@primer/octicons-react";
import { sendDesktop, type BranchRef, type GitState } from "@/lib/api/desktop";
import { Problem } from "./DockFrame";
import g from "./GitWorkspace.module.css";

export function BranchSwitcher({
  id,
  state,
  children,
  disabled,
}: {
  id: number;
  state: GitState;
  children: ReactNode;
  disabled: boolean;
}) {
  const client = useQueryClient();
  const drop = useRef<HTMLDivElement>(null);
  const start = useRef<{ x: number; y: number; dragging: boolean } | null>(
    null,
  );
  const suppressClick = useRef(false);
  const [ghost, setGhost] = useState<{
    name: string;
    x: number;
    y: number;
    over: boolean;
  } | null>(null);
  const switchTo = useMutation({
    mutationFn: (ref: string) =>
      sendDesktop<{ branch: string }>("/checkouts/" + id + "/branch", {
        ref,
        expected: state.detached ? "" : state.branch,
      }),
    onSettled: async () => {
      await Promise.all(
        [
          ["checkout", id],
          ["changes", id],
          ["file-diff", id],
        ].map((queryKey) => client.invalidateQueries({ queryKey })),
      );
    },
  });
  const locals = new Set(
    state.branches.filter((b) => !b.remote).map((b) => b.name),
  );
  const options = state.branches.filter((b) =>
    b.remote
      ? !locals.has(b.name.slice(b.name.indexOf("/") + 1))
      : state.detached || b.name !== state.branch,
  );
  function overTarget(e: PointerEvent) {
    const r = drop.current?.getBoundingClientRect();
    return Boolean(
      r &&
      e.clientX >= r.left &&
      e.clientX <= r.right &&
      e.clientY >= r.top &&
      e.clientY <= r.bottom,
    );
  }
  function move(e: PointerEvent<HTMLButtonElement>, b: BranchRef) {
    if (!start.current) return;
    if (
      Math.hypot(e.clientX - start.current.x, e.clientY - start.current.y) <
        5 &&
      !start.current.dragging
    )
      return;
    start.current.dragging = true;
    setGhost({ name: b.name, x: e.clientX, y: e.clientY, over: overTarget(e) });
  }
  function finish(e: PointerEvent<HTMLButtonElement>, b: BranchRef) {
    const dragged = start.current?.dragging;
    start.current = null;
    setGhost(null);
    if (dragged) {
      suppressClick.current = true;
      if (overTarget(e)) switchTo.mutate(b.ref);
    }
  }
  return (
    <section className={g.branches} aria-label="分支切换">
      <div className={g.branchHeader}>
        <div
          className={g.drop}
          data-over={ghost?.over || undefined}
          ref={drop}
          aria-label="当前分支"
        >
          {switchTo.isPending ? (
            <SyncIcon size={17} className="is-spinning" />
          ) : (
            <GitBranchIcon size={18} />
          )}
          <span>{state.detached ? "分离 HEAD" : "当前分支"}</span>
          <strong>{state.branch}</strong>
        </div>
        {children}
      </div>
      {options.length > 0 && (
        <>
          <small>点击分支，或拖到上方切换。</small>
          <div className={g.chips}>
            {options.map((b) => (
              <button
                type="button"
                key={b.ref}
                aria-label={"切换到 " + b.name}
                className={g.chip}
                disabled={disabled || switchTo.isPending}
                onPointerDown={(e) => {
                  if (e.button !== 0 || !e.isPrimary) return;
                  suppressClick.current = false;
                  start.current = {
                    x: e.clientX,
                    y: e.clientY,
                    dragging: false,
                  };
                  e.currentTarget.setPointerCapture(e.pointerId);
                }}
                onPointerMove={(e) => move(e, b)}
                onPointerUp={(e) => finish(e, b)}
                onPointerCancel={() => {
                  start.current = null;
                  setGhost(null);
                }}
                onClick={() => {
                  if (!suppressClick.current) switchTo.mutate(b.ref);
                  suppressClick.current = false;
                }}
              >
                {b.remote ? (
                  <CloudIcon size={14} />
                ) : (
                  <GitBranchIcon size={14} />
                )}{" "}
                {b.name}
              </button>
            ))}
          </div>
        </>
      )}
      {ghost && (
        <span
          aria-hidden
          className={g.ghost}
          style={{ left: ghost.x + 10, top: ghost.y + 10 }}
        >
          <GitBranchIcon size={14} /> {ghost.name}
        </span>
      )}
      {switchTo.error && <Problem message={switchTo.error.message} />}
    </section>
  );
}
