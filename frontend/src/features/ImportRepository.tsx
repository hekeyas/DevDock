"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  FileDirectoryIcon,
  MarkGithubIcon,
  SyncIcon,
} from "@primer/octicons-react";
import {
  desktop,
  sendDesktop,
  pickDirectory,
  useAccount,
  useLibrary,
  type Checkout,
  type GitHubRepo,
} from "@/lib/api/desktop";
import { LoadingState } from "@/components/LoadingState";
import { DockFrame, Problem } from "./DockFrame";
import { CloneLocationDialog } from "./CloneLocationDialog";
import { GitHubLogin } from "./GitHubLogin";
import s from "./Dock.module.css";
import f from "./NewRepository.module.css";

export function ImportRepository({ github }: { github: boolean }) {
  const router = useRouter();
  const client = useQueryClient();
  const account = useAccount();
  const library = useLibrary();
  const [mode, setMode] = useState<"directory" | "github">(
    github ? "github" : "directory",
  );
  const [directory, setDirectory] = useState("");
  const [address, setAddress] = useState("");
  const picker = useRef<AbortController | null>(null);
  useEffect(() => () => picker.current?.abort(), []);
  const pick = useMutation({
    mutationFn: async () => {
      const controller = new AbortController();
      picker.current = controller;
      try {
        return await pickDirectory(
          directory || library.data?.root || "",
          controller.signal,
        );
      } finally {
        picker.current = null;
      }
    },
    onSuccess: (value) => {
      if (value.directory) setDirectory(value.directory);
    },
  });
  const local = useMutation({
    mutationFn: () =>
      sendDesktop<Checkout>("/checkouts/import", {
        directory: directory.trim(),
      }),
    onSuccess: (row) => {
      void client.invalidateQueries({ queryKey: ["checkouts"] });
      router.push("/local/" + row.id);
    },
  });
  const remote = useMutation({
    mutationFn: () =>
      desktop<GitHubRepo>(
        "/repositories/lookup?address=" + encodeURIComponent(address.trim()),
      ),
  });
  const busy = pick.isPending || local.isPending || remote.isPending;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!busy) {
      if (mode === "github") remote.mutate();
      else local.mutate();
    }
  }
  const remoteMode = mode === "github";
  return (
    <DockFrame>
      <header className={s.heading}>
        <h1>导入仓库</h1>
      </header>
      <div className={f.form}>
        <div className={s.tabs} role="group" aria-label="导入来源">
          {(["directory", "github"] as const).map((source) => (
            <button
              key={source}
              type="button"
              disabled={busy}
              aria-pressed={mode === source}
              className={mode === source ? s.selected : undefined}
              onClick={() => {
                setMode(source);
                remote.reset();
                local.reset();
                pick.reset();
              }}
            >
              {source === "directory" ? (
                <FileDirectoryIcon size={16} />
              ) : (
                <MarkGithubIcon size={16} />
              )}
              {source === "directory" ? "本地目录" : "GitHub 地址"}
            </button>
          ))}
        </div>
        {remoteMode && !account.data?.login ? (
          account.isPending ? (
            <LoadingState label="正在读取 GitHub 账号…" />
          ) : account.error ? (
            <Problem
              message={account.error.message}
              retry={() => void account.refetch()}
            />
          ) : (
            <GitHubLogin disconnected={account.data?.disconnected === true} />
          )
        ) : (
          <form onSubmit={submit}>
            <div className={f.field}>
              <label htmlFor="import-source">
                {remoteMode ? "GitHub 仓库地址" : "Git 工作目录"}
              </label>
              <div className={f.nameLine}>
                <input
                  id="import-source"
                  required
                  autoComplete="off"
                  spellCheck={false}
                  value={remoteMode ? address : directory}
                  disabled={busy}
                  placeholder={
                    remoteMode
                      ? "https://github.com/owner/repo"
                      : "选择文件夹或输入绝对路径"
                  }
                  onChange={(e) => {
                    if (remoteMode) {
                      setAddress(e.target.value);
                      remote.reset();
                    } else {
                      setDirectory(e.target.value);
                      local.reset();
                    }
                  }}
                />
                {!remoteMode && (
                  <button
                    className={s.button}
                    type="button"
                    disabled={busy}
                    onClick={() => pick.mutate()}
                  >
                    <FileDirectoryIcon size={15} />
                    {pick.isPending ? "选择中…" : "浏览…"}
                  </button>
                )}
              </div>
              <small>
                {remoteMode
                  ? "支持 GitHub 链接、SSH 地址和 owner/repo。"
                  : "DevDock 会使用原目录中的文件、分支和提交记录。"}
              </small>
            </div>
            {(local.error || remote.error || pick.error) && (
              <Problem
                message={(local.error || remote.error || pick.error)!.message}
              />
            )}
            {remoteMode && library.error && (
              <Problem
                message={library.error.message}
                retry={() => void library.refetch()}
              />
            )}
            <div className={f.footer}>
              <button
                className={s.primary}
                type="submit"
                disabled={
                  busy ||
                  (remoteMode
                    ? !address.trim() || !library.data
                    : !directory.trim())
                }
              >
                {(remote.isPending || local.isPending) && (
                  <SyncIcon size={15} className="is-spinning" />
                )}
                {remoteMode
                  ? remote.isPending
                    ? "正在查找…"
                    : "选择克隆位置"
                  : local.isPending
                    ? "正在导入…"
                    : "导入本地仓库"}
              </button>
            </div>
          </form>
        )}
        {remoteMode && remote.data && account.data?.login && library.data && (
          <CloneLocationDialog
            repo={remote.data}
            defaultRoot={library.data.root}
            onClose={() => remote.reset()}
            onCloned={(row) => router.push("/local/" + row.id)}
          />
        )}
      </div>
    </DockFrame>
  );
}
