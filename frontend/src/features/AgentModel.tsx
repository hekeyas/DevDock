"use client";

import { useState, useRef, useEffect } from "react";
import Link from "next/link";
import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import { ChevronDownIcon, CpuIcon } from "@primer/octicons-react";
import { useWorkbench } from "@/components/WorkbenchContext";
import { desktop, sendDesktop } from "@/lib/api/desktop";
import type { Catalog, Preferences } from "./AgentSettings";
import a from "./AgentConsole.module.css";

export function AgentModel({
  id,
  disabled,
  visible,
}: {
  id?: number;
  disabled: boolean;
  visible: boolean;
}) {
  const client = useQueryClient();
  const { revealDocument } = useWorkbench();
  const popup = useRef<HTMLDetailsElement>(null);
  const [choice, setChoice] = useState<string>();
  const project = id !== undefined;
  const prefsKey = ["project-prefs", id];
  const path = "/checkouts/" + id + "/agent/settings";
  const catalog = useQuery({
    queryKey: ["model-catalog"],
    queryFn: () => desktop<Catalog>("/settings/agents"),
    enabled: visible,
    retry: false,
  });
  const prefs = useQuery({
    queryKey: prefsKey,
    queryFn: () => desktop<Preferences>(path),
    enabled: visible && project,
    retry: false,
  });
  const selected = project ? prefs.data?.profile : catalog.data?.default;
  const effective = selected || catalog.data?.default;
  const label =
    effective === "codex"
      ? "Codex CLI"
      : catalog.data?.models.find((m) => m.id === effective)?.model;
  const save = useMutation({
    mutationFn: async (profile: string) => {
      if (project) {
        const current = prefs.data!;
        const next = await sendDesktop<Preferences>(
          path,
          { ...current, profile },
          "PUT",
        );
        client.setQueryData(prefsKey, next);
      } else {
        const next = await sendDesktop<Catalog>(
          "/settings/agents/default",
          { profile, revision: catalog.data!.revision },
          "PUT",
        );
        client.setQueryData(["model-catalog"], next);
      }
    },
    onSuccess: () => {
      if (popup.current) popup.current.open = false;
      setChoice(undefined);
    },
  });
  useEffect(() => {
    if (!visible && popup.current) popup.current.open = false;
  }, [visible]);
  const scope = project ? "项目模型" : "默认模型";
  return (
    <details
      data-menu
      className={a.popover}
      ref={popup}
      onToggle={(e) => {
        if (!e.currentTarget.open) {
          setChoice(undefined);
          if (!save.isPending) save.reset();
        }
      }}
    >
      <summary
        aria-label={scope + " · " + (label ?? "选择模型")}
        title={scope + " · " + (label ?? "选择模型")}
      >
        <CpuIcon size={16} />
        <span>{label ?? "模型"}</span>
        <ChevronDownIcon size={14} />
      </summary>
      <div>
        <b>{scope}</b>
        <small>
          {project
            ? "仅影响当前项目，后续会话也会使用。"
            : "用于工作台和沿用默认模型的项目。"}
        </small>
        {catalog.data && selected !== undefined && (
          <>
            <select
              aria-label={scope}
              value={choice ?? selected}
              onChange={(e) => setChoice(e.target.value)}
              disabled={disabled || save.isPending}
            >
              {project && <option value="">沿用默认模型</option>}
              <option value="codex">本机 Codex CLI</option>
              {catalog.data.models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.model} · {m.provider}
                </option>
              ))}
            </select>
            {choice !== undefined && choice !== selected && (
              <button
                className={a.confirm}
                type="button"
                disabled={disabled || save.isPending}
                onClick={() => save.mutate(choice)}
              >
                {save.isPending ? "保存中…" : "保存为" + scope}
              </button>
            )}
          </>
        )}
        {(save.error || catalog.error || prefs.error) && (
          <span role="alert">
            {(save.error || catalog.error || prefs.error)?.message}
          </span>
        )}
        <Link href="/settings?tab=agents" onNavigate={revealDocument}>
          管理模型
        </Link>
      </div>
    </details>
  );
}
