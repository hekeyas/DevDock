"use client";

import Link from "next/link";
import { Fragment, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircleIcon, CodeIcon } from "@primer/octicons-react";
import { desktop, type FileChanges } from "@/lib/api/desktop";
import { LoadingState } from "@/components/LoadingState";
import { Problem } from "./DockFrame";
import s from "./Dock.module.css";
import g from "./GitWorkspace.module.css";

const labels: Record<string, string> = {
  M: "修改",
  A: "新增",
  D: "删除",
  T: "类型变更",
  U: "冲突",
  R: "重命名",
  C: "复制",
};
function status(code: string) {
  return code === "??"
    ? "未跟踪"
    : [
        code[0] !== " " && "已暂存" + (labels[code[0]] ?? code[0]),
        code[1] !== " " && (labels[code[1]] ?? code[1]),
      ]
        .filter(Boolean)
        .join(" / ");
}
function FileDiff({ id, path }: { id: number; path: string }) {
  const diff = useQuery({
    queryKey: ["file-diff", id, path],
    queryFn: ({ signal }) =>
      desktop<{
        message: string | null;
        sections: { label: string; patch: string; truncated: boolean }[];
      }>("/checkouts/" + id + "/diff?path=" + encodeURIComponent(path), {
        signal,
      }),
    refetchInterval: 3500,
    refetchOnMount: "always",
    retry: false,
  });
  if (diff.isPending) return <LoadingState label="正在读取文件差异…" />;
  if (diff.error)
    return (
      <Problem message={diff.error.message} retry={() => void diff.refetch()} />
    );
  return (
    <div className={g.patch} aria-label={path + " 的差异"}>
      {diff.data.message ||
        diff.data.sections.map((section) => (
          <div key={section.label}>
            <h3>{section.label}</h3>
            <pre>
              {section.patch.split("\n").map((line, i) => (
                <code
                  key={i}
                  className={
                    line.startsWith("+")
                      ? g.added
                      : line.startsWith("-")
                        ? g.removed
                        : line.startsWith("@@")
                          ? g.hunk
                          : undefined
                  }
                >
                  {line || " "}
                </code>
              ))}
            </pre>
            {section.truncated && <small>当前仅显示前 96 KiB 的差异。</small>}
          </div>
        ))}
    </div>
  );
}

export function WorktreeChanges({
  id,
  data,
  editor = false,
  initialFile,
}: {
  id: number;
  data: FileChanges;
  editor?: boolean;
  initialFile?: string;
}) {
  const [selected, setSelected] = useState<string | null>(initialFile ?? null);
  return (
    <section className={s.list + " page-enter"} aria-label="本地更改">
      {data.changes.length ? (
        <>
          <header>
            <span>文件</span>
            <small>{data.change_count} 项更改</small>
          </header>
          {data.changes.map((file) => (
            <Fragment key={file.path}>
              <div className={s.file}>
                <button
                  type="button"
                  className={g.fileSelect}
                  aria-expanded={selected === file.path}
                  onClick={() =>
                    setSelected(selected === file.path ? null : file.path)
                  }
                >
                  <code>{file.path}</code>
                </button>
                <div className={g.fileActions}>
                  <small>{status(file.code)}</small>
                  {!editor && (
                    <Link
                      href={
                        "/local/" +
                        id +
                        "/editor?file=" +
                        encodeURIComponent(file.path)
                      }
                      title="在编辑器查看"
                      aria-label={"在编辑器查看 " + file.path}
                    >
                      <CodeIcon size={16} />
                    </Link>
                  )}
                </div>
              </div>
              {selected === file.path && <FileDiff id={id} path={file.path} />}
            </Fragment>
          ))}
          {data.change_count > data.changes.length && (
            <p className={s.muted}>
              显示前 {data.changes.length} 项，共 {data.change_count} 项。
            </p>
          )}
        </>
      ) : (
        <div className={s.empty}>
          <CheckCircleIcon size={24} />
          <strong>工作区干净</strong>
        </div>
      )}
      {initialFile &&
        selected === initialFile &&
        !data.changes.some((f) => f.path === initialFile) && (
          <FileDiff id={id} path={initialFile} />
        )}
    </section>
  );
}
