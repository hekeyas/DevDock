"use client";

import { useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronUpIcon,
  ChevronDownIcon,
  FileCodeIcon,
  FileDiffIcon,
  XIcon,
} from "@primer/octicons-react";
import { useWorkbench } from "@/components/WorkbenchContext";
import { desktop } from "@/lib/api/desktop";
import a from "./AgentConsole.module.css";

export type Preview =
  | { kind: "source"; path: string; line?: number; version?: string }
  | { kind: "patch"; patch: string; files: string[] };

function Source({
  id,
  path,
  close,
  line = 1,
  version: expected,
}: {
  id: number;
  path: string;
  close: () => void;
  line?: number;
  version?: string;
}) {
  const [at, setAt] = useState(line);
  const { revealDocument } = useWorkbench();
  const base = "/checkouts/" + id + "/map";
  // Use the same versioned, read-only excerpts as the project map.
  const graph = useQuery({
    queryKey: ["project-map", id],
    queryFn: ({ signal }) => desktop<{ version: string }>(base, { signal }),
    retry: false,
    enabled: !expected,
  });
  const version = expected ?? graph.data?.version;
  const radius = expected ? 9 : 4;
  const excerpt = useQuery({
    queryKey: [
      expected ? "agent-evidence" : "project-map-source",
      id,
      version,
      path,
      at,
    ],
    queryFn: ({ signal }) =>
      desktop<{ start: number; lines: string[] }>(
        base +
          "/source?" +
          new URLSearchParams({
            path,
            line: String(at),
            version: version!,
            ...(expected ? { evidence: "true" } : {}),
          }),
        { signal },
      ),
    enabled: !!version,
    ...(expected ? { gcTime: 0, refetchOnMount: "always" as const } : {}),
    retry: false,
  });
  const error = (expected ? null : graph.error) ?? excerpt.error;
  const data = expected && excerpt.isFetching ? undefined : excerpt.data;
  return (
    <>
      <div className={a.filepath}>{path}</div>
      {error ? (
        <p role="alert">
          {expected && error.message.includes("工作区已变化")
            ? "源码已更新，请重新定位后再查看。"
            : error.message}
        </p>
      ) : data ? (
        <pre className={a.source}>
          {data.lines.map((text, i) => (
            <code key={i} data-highlight={data.start + i === line || undefined}>
              <span>{data.start + i}</span>
              {text || " "}
            </code>
          ))}
        </pre>
      ) : (
        <p>正在读取源码…</p>
      )}
      <div className={a.previewBar}>
        <button
          type="button"
          title="向上查看"
          aria-label="向上查看"
          disabled={at <= 1}
          onClick={() => setAt(Math.max(1, at - radius))}
        >
          <ChevronUpIcon />
        </button>
        <button
          type="button"
          title="向下查看"
          aria-label="向下查看"
          disabled={!data || data.start + data.lines.length <= at + radius}
          onClick={() => setAt(at + radius)}
        >
          <ChevronDownIcon />
        </button>
        <Link
          href={
            "/local/" +
            id +
            "/editor?view=source&file=" +
            encodeURIComponent(path)
          }
          onNavigate={() => {
            close();
            revealDocument();
          }}
        >
          在编辑器打开
        </Link>
      </div>
    </>
  );
}

export function AgentPreview({
  id,
  preview,
  close,
}: {
  id: number;
  preview: Preview;
  close: () => void;
}) {
  const back = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    const prior = document.activeElement;
    const button = back.current;
    button?.focus({ preventScroll: true });
    return () => {
      if (
        prior instanceof HTMLElement &&
        button?.closest("aside")?.contains(document.activeElement)
      )
        prior.focus({ preventScroll: true });
    };
  }, []);
  return (
    <aside className={a.inspector} aria-label="代码预览">
      <header>
        {preview.kind === "patch" ? (
          <>
            <FileDiffIcon />
            补丁对比
          </>
        ) : (
          <>
            <FileCodeIcon />
            源码预览
          </>
        )}
        <button
          ref={back}
          type="button"
          aria-label="关闭预览"
          title="关闭预览"
          onClick={close}
        >
          <XIcon size={18} />
        </button>
      </header>
      {preview.kind === "source" ? (
        <Source
          key={preview.path + ":" + preview.line + ":" + preview.version}
          id={id}
          close={close}
          {...preview}
        />
      ) : (
        <>
          <div className={a.filepath}>
            {preview.files.map((file) => (
              <div key={file}>{file}</div>
            ))}
          </div>
          <pre className={a.source}>
            {preview.patch.split("\n").map((line, i) => (
              <code
                key={i}
                data-diff={
                  line.startsWith("+++ ") || line.startsWith("--- ")
                    ? "file"
                    : line.startsWith("+")
                      ? "add"
                      : line.startsWith("-")
                        ? "remove"
                        : line.startsWith("@@")
                          ? "hunk"
                          : undefined
                }
              >
                {line || " "}
              </code>
            ))}
          </pre>
        </>
      )}
    </aside>
  );
}
