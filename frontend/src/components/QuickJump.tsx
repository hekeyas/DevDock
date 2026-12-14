"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRightIcon,
  CodeIcon,
  FileDirectoryIcon,
  GearIcon,
  MarkGithubIcon,
  PlusIcon,
  SearchIcon,
  WorkflowIcon,
  XIcon,
  DownloadIcon,
} from "@primer/octicons-react";
import { useLibrary } from "@/lib/api/desktop";
import { useWorkbench } from "./WorkbenchContext";
import s from "./QuickJump.module.css";

const pages = [
  { href: "/local", name: "本地仓库", icon: FileDirectoryIcon },
  { href: "/", name: "GitHub 仓库", icon: MarkGithubIcon },
  { href: "/import", name: "导入仓库", icon: DownloadIcon },
  { href: "/new", name: "新建仓库", icon: PlusIcon },
  { href: "/settings", name: "设置", icon: GearIcon },
  { href: "/settings?tab=agents", name: "模型供应商", icon: GearIcon },
];

export function QuickJump() {
  const router = useRouter();
  const { revealDocument } = useWorkbench();
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [opened, setOpened] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [shortcut, setShortcut] = useState("⌘ K");
  useEffect(() => {
    if (!/Mac|iPhone|iPad/.test(navigator.platform)) setShortcut("Ctrl K");
  }, []);
  const { data } = useLibrary();
  const projects = (opened ? (data?.items ?? []) : [])
    .filter((r) => r.status === "ready")
    .flatMap((r) => {
      const href = "/local/" + r.id;
      return [
        { href, name: r.full_name, icon: FileDirectoryIcon },
        {
          href: href + "/map",
          name: r.full_name + " · 项目脉络图",
          icon: WorkflowIcon,
        },
        {
          href: href + "/editor",
          name: r.full_name + " · 编辑器",
          icon: CodeIcon,
        },
      ];
    });
  const results = [...projects, ...pages].filter((r) =>
    query
      .trim()
      .toLowerCase()
      .split(/\s+/)
      .every((word) =>
        (r.name + (r.href.endsWith("/map") ? " 图谱 功能地图 map" : ""))
          .toLowerCase()
          .includes(word),
      ),
  );
  const current = Math.min(active, results.length - 1);
  function show() {
    setOpened(true);
    setQuery("");
    setActive(0);
    dialog.current?.showModal();
    input.current?.focus();
  }
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        (e.metaKey || e.ctrlKey) &&
        e.key.toLowerCase() === "k" &&
        !e.isComposing
      ) {
        if (
          document.querySelector(
            'dialog[open], [role="dialog"][aria-modal="true"]',
          ) &&
          !dialog.current?.open
        )
          return;
        e.preventDefault();
        if (dialog.current?.open) dialog.current.close();
        else show();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  useEffect(() => {
    dialog.current
      ?.querySelector('[aria-selected="true"]')
      ?.scrollIntoView({ block: "nearest" });
  }, [current, query]);
  function go(href: string) {
    dialog.current?.close();
    revealDocument();
    router.push(href);
  }
  return (
    <>
      <button
        className={s.trigger}
        onClick={show}
        aria-label="快速跳转"
        aria-keyshortcuts="Meta+K Control+K"
        title="快速跳转 (⌘ / Ctrl + K)"
      >
        <SearchIcon size={15} />
        <span>搜索项目或页面</span>
        <kbd>{shortcut}</kbd>
      </button>
      <dialog
        onClose={() => setOpened(false)}
        ref={dialog}
        className={s.dialog}
        aria-label="快速跳转"
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current.close();
        }}
      >
        <div>
          <div className={s.search}>
            <SearchIcon size={18} />
            <input
              ref={input}
              value={query}
              placeholder="输入项目名、图谱或页面名称"
              role="combobox"
              aria-label="搜索项目或页面"
              aria-expanded="true"
              aria-controls="jump-results"
              aria-activedescendant={
                current >= 0 ? "jump-" + current : undefined
              }
              onChange={(e) => {
                setQuery(e.target.value);
                setActive(0);
              }}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || !results.length) return;
                if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                  e.preventDefault();
                  setActive(
                    (current +
                      (e.key === "ArrowDown" ? 1 : -1) +
                      results.length) %
                      results.length,
                  );
                }
                if (e.key === "Enter") {
                  e.preventDefault();
                  go(results[current].href);
                }
              }}
            />
            <button aria-label="关闭" onClick={() => dialog.current?.close()}>
              <XIcon size={17} />
            </button>
          </div>
          <div
            role="listbox"
            id="jump-results"
            aria-label="匹配的入口"
            className={s.options}
          >
            {results.map(({ href, name, icon: Icon }, i) => (
              <button
                role="option"
                id={"jump-" + i}
                tabIndex={-1}
                key={href}
                aria-selected={current === i}
                onClick={() => go(href)}
              >
                <Icon size={16} />
                <span>{name}</span>
                <ArrowRightIcon size={14} />
              </button>
            ))}
          </div>
          {!results.length && <p>没有找到匹配的本地项目或页面</p>}
          <footer>↑ ↓ 选择　 Enter 打开　 Esc 关闭</footer>
        </div>
      </dialog>
    </>
  );
}
