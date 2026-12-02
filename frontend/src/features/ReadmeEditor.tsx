"use client";

import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { EyeIcon, FileIcon, PencilIcon } from "@primer/octicons-react";
import s from "./NewRepository.module.css";

export function MarkdownPreview({ source }: { source: string }) {
  return (
    <article className={s.markdown} aria-label="Markdown 预览">
      {source.trim() ? (
        <Markdown
          remarkPlugins={[remarkGfm]}
          skipHtml
          components={{
            a: ({ children, href }) => (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            ),
          }}
        >
          {source}
        </Markdown>
      ) : (
        <p>README 还没有内容。</p>
      )}
    </article>
  );
}

export function ReadmeEditor({
  value,
  onChange,
  previewRequest = 0,
}: {
  value: string;
  onChange: (text: string) => void;
  previewRequest?: number;
}) {
  const [preview, setPreview] = useState(false);
  useEffect(() => {
    if (previewRequest) setPreview(true);
  }, [previewRequest]);
  const [error, setError] = useState("");
  const upload = useRef<HTMLInputElement>(null);
  async function load(file?: File) {
    if (!file) return;
    try {
      if (file.size > 65536 * 4)
        throw new Error("README 最多支持 65,536 个字符。");
      const text = await file.text();
      if (text.length > 65536)
        throw new Error("README 最多支持 65,536 个字符。");
      onChange(text);
      setPreview(true);
      setError("");
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "无法读取 Markdown 文件。",
      );
    }
  }
  return (
    <div className={s.readmeBox}>
      <div className={s.readmeTools} role="group" aria-label="README 视图">
        <button
          type="button"
          aria-pressed={!preview}
          onClick={() => setPreview(false)}
        >
          <PencilIcon size={14} /> 编辑
        </button>
        <button
          type="button"
          aria-pressed={preview}
          onClick={() => setPreview(true)}
        >
          <EyeIcon size={15} /> 预览
        </button>
        <button
          type="button"
          className={s.upload}
          onClick={() => upload.current?.click()}
        >
          <FileIcon size={14} /> 载入 .md
        </button>
        <input
          ref={upload}
          type="file"
          accept=".md,.markdown,text/markdown"
          hidden
          onChange={(e) => {
            void load(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </div>
      {preview ? (
        <MarkdownPreview source={value} />
      ) : (
        <textarea
          className={s.readmeInput}
          aria-label="README Markdown"
          value={value}
          maxLength={65536}
          spellCheck={false}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
      {error && (
        <p className={s.inlineError} role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
