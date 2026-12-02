"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import {
  FileDirectoryIcon,
  DownloadIcon,
  MarkGithubIcon,
  PlusIcon,
} from "@primer/octicons-react";
import { useLibrary } from "@/lib/api/desktop";
import { LinkPending } from "@/components/LinkPending";
import s from "./Dock.module.css";

export function DockFrame({ children }: { children: ReactNode }) {
  const path = usePathname();
  const local = path === "/local" || path.startsWith("/local/");
  const library = useLibrary();
  return (
    <div className={s.layout} data-dock-layout>
      <aside className={s.sidebar} aria-label="仓库侧栏">
        <div className={s.sideLabel}>仓库</div>
        <nav aria-label="仓库导航" className={s.navigation}>
          <Link
            aria-label="GitHub 仓库"
            aria-current={path === "/" ? "page" : undefined}
            href="/"
          >
            <MarkGithubIcon size={17} />
            <span>
              GitHub<span className={s.navSuffix}> 仓库</span>
            </span>
            <LinkPending />
          </Link>
          <Link
            aria-label="本地仓库"
            aria-current={local ? "page" : undefined}
            href="/local"
          >
            <FileDirectoryIcon size={18} />
            <span>
              本地<span className={s.navSuffix}>仓库</span>
            </span>
            {library.data && (
              <span className={s.count}>{library.data.items.length}</span>
            )}
            <LinkPending />
          </Link>
          <Link
            aria-label="新建仓库"
            aria-current={path === "/new" ? "page" : undefined}
            href="/new"
          >
            <PlusIcon size={17} />
            <span>
              新建<span className={s.navSuffix}>仓库</span>
            </span>
            <LinkPending />
          </Link>
          <Link
            aria-label="导入仓库"
            aria-current={path === "/import" ? "page" : undefined}
            href="/import"
          >
            <DownloadIcon size={17} />
            <span>
              导入<span className={s.navSuffix}>仓库</span>
            </span>
            <LinkPending />
          </Link>
        </nav>
      </aside>
      <main id="main" className={`${s.content} page-enter`} tabIndex={0}>
        {children}
      </main>
    </div>
  );
}

export function Problem({
  message,
  retry,
}: {
  message: string;
  retry?: () => void;
}) {
  return (
    <div className={s.problem} role="alert">
      {message}
      {retry && (
        <button className={s.button} onClick={retry}>
          重试
        </button>
      )}
    </div>
  );
}
