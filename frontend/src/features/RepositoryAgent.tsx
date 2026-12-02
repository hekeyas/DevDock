"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { HubotIcon, SyncIcon } from "@primer/octicons-react";
import { sendDesktop } from "@/lib/api/desktop";
import { MarkdownPreview } from "./ReadmeEditor";
import { Problem } from "./DockFrame";
import s from "./Dock.module.css";
import f from "./NewRepository.module.css";

export interface RepositoryDraft {
  name: string;
  description: string;
  readme: string;
}

export function RepositoryAgent({
  name,
  description,
  onApply,
}: {
  name: string;
  description: string;
  onApply: (draft: RepositoryDraft) => void;
}) {
  const [brief, setBrief] = useState("");
  const [applied, setApplied] = useState(false);
  const draft = useMutation({
    mutationFn: () =>
      sendDesktop<RepositoryDraft>("/repositories/draft", {
        brief,
        name,
        description,
      }),
    retry: false,
  });
  return (
    <details className={f.agent}>
      <summary>
        <HubotIcon size={18} /> 用 Agent 起草
      </summary>
      <div className={f.agentBody}>
        <label htmlFor="project-brief">这个项目要做什么？</label>
        <textarea
          id="project-brief"
          value={brief}
          maxLength={4000}
          rows={3}
          disabled={draft.isPending}
          placeholder="例如，给读书小组做一个记录书目和读书笔记的工具"
          onChange={(e) => {
            setBrief(e.target.value);
            setApplied(false);
          }}
        />
        <button
          type="button"
          className={s.button}
          disabled={!brief.trim() || draft.isPending}
          onClick={() => {
            setApplied(false);
            draft.mutate();
          }}
        >
          {draft.isPending && <SyncIcon size={14} className="is-spinning" />}
          {draft.isPending ? "正在起草…" : "生成草稿"}
        </button>
        {draft.error && <Problem message={draft.error.message} />}
        {draft.data && (
          <div className={f.suggestion}>
            <strong>{draft.data.name}</strong>
            <p>{draft.data.description}</p>
            <details>
              <summary>预览草稿 README</summary>
              <MarkdownPreview source={draft.data.readme} />
            </details>
            <button
              type="button"
              className={s.button}
              onClick={() => {
                onApply(draft.data);
                draft.reset();
                setApplied(true);
              }}
            >
              采用草稿
            </button>
          </div>
        )}
        {applied && <small role="status">草稿已填入，可以继续编辑。</small>}
      </div>
    </details>
  );
}
