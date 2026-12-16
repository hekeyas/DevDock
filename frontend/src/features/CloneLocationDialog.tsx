"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileDirectoryIcon, SyncIcon, XIcon } from "@primer/octicons-react";
import {
  pickDirectory,
  enqueue,
  saveCloneRoot,
  type Checkout,
  type Library,
} from "@/lib/api/desktop";
import s from "./Dock.module.css";
import d from "./CloneLocationDialog.module.css";

type CloneRepo = Pick<Checkout, "id" | "full_name"> & { directory?: string };

function childPath(directory: string, name: string) {
  if (directory.includes("\\")) {
    return directory.replace(/[\\/]+$/, "") + "\\" + name.replaceAll("/", "\\");
  }
  return directory.replace(/\/+$/, "") + "/" + name;
}

function cloneRoot(directory: string) {
  const sep = directory.includes("\\") ? "\\" : "/";
  const parent = directory.split(sep).slice(0, -2).join(sep);
  return /^[A-Za-z]:$/.test(parent) ? parent + sep : parent || sep;
}

export function CloneLocationDialog({
  defaultRoot,
  repo,
  onCloned,
  onClose,
}: {
  defaultRoot: string;
  repo?: CloneRepo;
  onCloned?: (checkout: Checkout) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const pathId = useId();
  const client = useQueryClient();
  const previousRoot = repo?.directory
    ? cloneRoot(repo.directory)
    : defaultRoot;
  const [custom, setCustom] = useState(!repo || previousRoot !== defaultRoot);
  const [path, setPath] = useState(previousRoot);
  const pickerRequest = useRef<AbortController | null>(null);
  const root = custom ? path : defaultRoot;
  const save = useMutation({
    mutationFn: async () => {
      if (repo) {
        const checkout = await enqueue(repo.id, root);
        await Promise.all([
          client.invalidateQueries({ queryKey: ["checkouts"] }),
          client.invalidateQueries({ queryKey: ["checkout", repo.id] }),
        ]);
        onCloned?.(checkout);
      } else {
        const saved = await saveCloneRoot(root);
        await client.cancelQueries({ queryKey: ["checkouts"] });
        client.setQueryData<Library>(["checkouts"], (old) =>
          old ? { ...old, root: saved.root } : old,
        );
        void client.invalidateQueries({ queryKey: ["checkouts"] });
      }
    },
    onSuccess: onClose,
  });

  const picker = useMutation({
    mutationFn: async () => {
      const controller = new AbortController();
      pickerRequest.current = controller;
      try {
        return await pickDirectory(path, controller.signal);
      } finally {
        pickerRequest.current = null;
      }
    },
    onSuccess: ({ directory }) => {
      if (directory !== null) {
        setPath(directory);
        save.reset();
      }
    },
  });
  const busy = save.isPending || picker.isPending;

  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => {
      pickerRequest.current?.abort();
      node.close();
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      className={d.dialog}
      aria-labelledby={title}
      onCancel={(e) => {
        e.preventDefault();
        if (!save.isPending) onClose();
      }}
    >
      <header className={d.header}>
        <h2 id={title}>{repo ? "克隆到本地" : "修改默认克隆目录"}</h2>
        <button
          type="button"
          className={d.close}
          disabled={save.isPending}
          aria-label="关闭"
          onClick={onClose}
        >
          <XIcon size={18} />
        </button>
      </header>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!busy) save.mutate();
        }}
      >
        <div className={d.body}>
          {repo && (
            <fieldset className={d.choices} disabled={busy}>
              <legend>{repo.full_name}</legend>
              <label>
                <input
                  type="radio"
                  name="clone-location"
                  checked={!custom}
                  onChange={() => {
                    setCustom(false);
                    save.reset();
                  }}
                />
                <span>
                  使用默认目录<code>{defaultRoot}</code>
                </span>
              </label>
              <label>
                <input
                  type="radio"
                  name="clone-location"
                  checked={custom}
                  onChange={() => {
                    setCustom(true);
                    save.reset();
                  }}
                />
                <span>自选目录</span>
              </label>
            </fieldset>
          )}
          {custom && (
            <div className={d.field}>
              <label htmlFor={pathId}>父目录</label>
              <div className={d.pathLine}>
                <input
                  id={pathId}
                  value={path}
                  required
                  spellCheck={false}
                  autoComplete="off"
                  disabled={busy}
                  placeholder="输入绝对路径或 ~/ 开头的路径"
                  onChange={(e) => {
                    setPath(e.target.value);
                    picker.reset();
                    save.reset();
                  }}
                />
                <button
                  className={s.button}
                  type="button"
                  disabled={busy}
                  onClick={() => picker.mutate()}
                >
                  {picker.isPending ? (
                    <SyncIcon size={15} className="is-spinning" />
                  ) : (
                    <FileDirectoryIcon size={15} />
                  )}
                  {picker.isPending ? "选择中…" : "浏览…"}
                </button>
              </div>
            </div>
          )}
          {repo && root.trim() && (
            <div className={d.preview}>
              <span>仓库将保存到</span>
              <code>{childPath(root, repo.full_name)}</code>
            </div>
          )}
          {!repo && (
            <p className={d.hint}>
              之后克隆的仓库会按「所有者 / 仓库名」保存在此目录下。
            </p>
          )}
          {custom && picker.error && (
            <p className={d.error} role="alert">
              {picker.error.message}
            </p>
          )}
          {save.error && (
            <p className={d.error} role="alert">
              {save.error.message}
            </p>
          )}
        </div>
        <div className={d.footer}>
          <button
            type="button"
            className={s.button}
            disabled={save.isPending}
            onClick={onClose}
          >
            取消
          </button>
          <button
            type="submit"
            className={s.primary}
            disabled={busy || !root.trim()}
          >
            {save.isPending && <SyncIcon size={14} className="is-spinning" />}
            {repo
              ? save.isPending
                ? "正在创建任务…"
                : "开始克隆"
              : save.isPending
                ? "正在保存…"
                : "保存默认目录"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
