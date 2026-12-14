"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useRef, useState, useTransition } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowDownIcon,
  ArrowRightIcon,
  CodeIcon,
  FileDirectoryIcon,
  FilterIcon,
  GitBranchIcon,
  OrganizationIcon,
  PulseIcon,
  RepoIcon,
  WorkflowIcon,
  PlusIcon,
  SearchIcon,
  SyncIcon,
  XIcon,
} from "@primer/octicons-react";
import {
  dateLabel,
  desktop,
  type Checkout,
  type GitHubRepo,
  useAccount,
  useLibrary,
  visibility,
  working,
} from "@/lib/api/desktop";
import { DockFrame, Problem } from "./DockFrame";
import { RepositoryFilterMenu } from "./RepositoryFilterMenu";
import { GitHubLogin } from "./GitHubLogin";
import { CloneLocationDialog } from "./CloneLocationDialog";
import { LoadingState } from "@/components/LoadingState";
import { LinkPending } from "@/components/LinkPending";
import c from "./RepositoryGroups.module.css";
import s from "./Dock.module.css";

const languageColors: Record<string, string> = {
  TypeScript: "#3178c6",
  JavaScript: "#d7a719",
  Vue: "#319577",
  Python: "#3978ac",
  Java: "#bd7241",
  "C++": "#ca5384",
  HTML: "#e0613c",
  CSS: "#7351bb",
  Go: "#159eba",
  Rust: "#ac6240",
  Swift: "#ef7441",
  Kotlin: "#9060e1",
};

function RepoTitle({ row }: { row: GitHubRepo | Checkout }) {
  const [owner, repo] = row.full_name.split("/");
  const name = (
    <>
      {repo && <span>{owner} / </span>}
      <strong>{repo ?? owner}</strong>
    </>
  );
  return (
    <div className={s.repoTitle}>
      {"directory" in row ? (
        <Link className={s.repoName} href={"/local/" + row.id}>
          {name}
        </Link>
      ) : (
        <a
          className={s.repoName}
          href={"https://github.com/" + row.full_name}
          target="_blank"
          rel="noreferrer"
        >
          {name}
        </a>
      )}
      <span className={s.badge}>{visibility(row.visibility)}</span>
    </div>
  );
}

type Repository = GitHubRepo | Checkout;
type GroupBy = "none" | "owner" | "language" | "status";
interface RepositoryGroup {
  name: string;
  rows: Repository[];
  total: number;
}

const groupLabels = {
  none: "不分组",
  owner: "所有者",
  language: "主要语言",
  status: "克隆状态",
};
const visibilityOptions = [
  { value: "all", label: "全部可见性" },
  { value: "public", label: "公开" },
  { value: "private", label: "私有" },
  { value: "internal", label: "组织内部" },
];
const statusLabels: Record<Checkout["status"], string> = {
  queued: "待克隆",
  cloning: "克隆中",
  ready: "已克隆",
  failed: "克隆失败",
};

function groupName(row: Repository, by: GroupBy) {
  if (by === "none") return "本地项目";
  if (by === "language" && "language" in row)
    return row.language || "未标注语言";
  if (by === "status" && "status" in row)
    return row.visibility === "local" ? "已导入" : statusLabels[row.status];
  return row.full_name.includes("/") ? row.full_name.split("/")[0] : "本机";
}

function groupRepositories(
  source: Repository[],
  by: GroupBy,
  search: string,
  access: string,
) {
  const groups = new Map<string, RepositoryGroup>();
  const query = search.trim().toLowerCase();
  for (const row of source) {
    const name = groupName(row, by);
    let group = groups.get(name);
    if (!group) {
      group = { name, rows: [], total: 0 };
      groups.set(name, group);
    }
    group.total++;
    if (access !== "all" && row.visibility !== access) continue;
    const extra =
      "description" in row ? [row.description, row.language] : [row.directory];
    if (
      [row.full_name, ...extra]
        .join(" ")
        .toLowerCase()
        .includes(query.startsWith("~/") ? query.slice(1) : query)
    )
      group.rows.push(row);
  }
  return [...groups.values()].sort(
    (a, b) => b.total - a.total || a.name.localeCompare(b.name, "zh-CN"),
  );
}

function RepositoryRow({
  row,
  imported,
  onClone,
  disabled,
}: {
  row: Repository;
  imported?: Checkout;
  onClone: (repo: Repository) => void;
  disabled: boolean;
}) {
  const cloud = "default_branch" in row ? row : null;
  const disk = "directory" in row ? row : null;
  return (
    <article className={s.row}>
      <span className={s.repoIcon} data-local={Boolean(disk)}>
        {disk ? <FileDirectoryIcon size={20} /> : <RepoIcon size={19} />}
      </span>
      <div className={s.rowText}>
        <RepoTitle row={row} />
        {cloud?.description && <p>{cloud.description}</p>}
        {disk ? (
          <>
            <code className={s.directory} title={disk.directory}>
              {disk.directory.replace(/^\/(?:Users|home)\/[^/]+\//, "~/")}
            </code>
            <small className={s.checkoutStatus} data-status={disk.status}>
              {disk.message}
              {working(disk) && disk.percent !== null
                ? " · " + disk.percent + "%"
                : ""}
            </small>
          </>
        ) : (
          cloud && (
            <div className={s.meta}>
              {cloud.language && (
                <span>
                  <i
                    style={{ backgroundColor: languageColors[cloud.language] }}
                  />
                  {cloud.language}
                </span>
              )}
              <span>
                <GitBranchIcon size={13} />
                {cloud.default_branch}
              </span>
              {cloud.pushed_at && (
                <span>推送于 {dateLabel(cloud.pushed_at)}</span>
              )}
            </div>
          )
        )}
      </div>
      {(imported && imported.status !== "failed") || disk ? (
        <div className={s.rowActions}>
          {disk?.status === "ready" && (
            <Link className={s.button} href={"/local/" + row.id + "/map"}>
              <WorkflowIcon size={15} />
              图谱
              <LinkPending />
            </Link>
          )}
          <Link
            className={disk?.status === "ready" ? s.primary : s.button}
            href={"/local/" + row.id}
          >
            {(disk ?? imported)?.status === "ready"
              ? disk
                ? "工作区"
                : "打开仓库"
              : "查看任务"}
            <ArrowRightIcon size={14} />
            <LinkPending />
          </Link>
          {disk?.status === "ready" && (
            <Link className={s.button} href={"/local/" + row.id + "/editor"}>
              <CodeIcon size={15} /> 编辑器
              <LinkPending />
            </Link>
          )}
        </div>
      ) : (
        <button
          className={s.button}
          disabled={disabled}
          onClick={() => onClone(imported ?? row)}
        >
          <ArrowDownIcon size={14} />
          {imported?.status === "failed" ? "重试克隆" : "克隆到本地"}
        </button>
      )}
    </article>
  );
}

function RepositoryList({
  local,
  source,
  checkouts,
  root,
  loading,
}: {
  local: boolean;
  source?: Repository[];
  checkouts?: Checkout[];
  root?: string;
  loading: boolean;
}) {
  const router = useRouter();
  const [selection, setSelection] = useState<Repository | null>(null);
  const params = useSearchParams();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const searchInput = useRef<HTMLInputElement>(null);
  const [access, setAccess] = useState("all");
  const [limit, setLimit] = useState(30);
  const defaultGrouping = local ? "none" : "language";
  const modes: GroupBy[] = local
    ? ["none", "owner", "status"]
    : ["language", "owner"];
  const grouping =
    modes.find((mode) => mode === params.get("group")) ??
    (local && params.has("category") ? "owner" : defaultGrouping);
  const GroupIcon = {
    none: RepoIcon,
    owner: OrganizationIcon,
    language: CodeIcon,
    status: PulseIcon,
  }[grouping];
  const groups = groupRepositories(source ?? [], grouping, search, access);
  const category = grouping === "none" ? "" : (params.get("category") ?? "");
  const [expanded, setExpanded] = useState(false);
  const filtering =
    access !== "all" || !!category || grouping !== defaultGrouping;
  const matches = groups.filter(
    (group) => !category || group.name === category,
  );
  const matchCount = matches.reduce((sum, group) => sum + group.rows.length, 0);
  const totalCount = groups.reduce((sum, group) => sum + group.rows.length, 0);
  const categoryOptions = groups.map((group) => ({
    value: group.name,
    label: group.name + "（" + group.rows.length + "）",
  }));
  if (category && !categoryOptions.some((entry) => entry.value === category))
    categoryOptions.unshift({ value: category, label: category + "（0）" });
  categoryOptions.unshift({
    value: "",
    label: source ? "全部分类（" + totalCount + "）" : "全部分类",
  });
  const lookup = new Map(checkouts?.map((row) => [row.id, row]));
  const page = [];
  let remaining = limit;
  for (const group of matches) {
    if (!remaining) break;
    if (!group.rows.length) continue;
    const visible = group.rows.slice(0, remaining);
    page.push({ group, visible });
    remaining -= visible.length;
  }

  function selectCategory(by: GroupBy, name: string) {
    const url = new URL(window.location.href);
    if (by === defaultGrouping) url.searchParams.delete("group");
    else url.searchParams.set("group", by);
    if (name) url.searchParams.set("category", name);
    else url.searchParams.delete("category");
    window.history.replaceState(null, "", url);
    setLimit(30);
  }

  function clearFilters(by: GroupBy = grouping) {
    setSearch("");
    setAccess("all");
    selectCategory(by, "");
  }

  return (
    <>
      <div className={c.controls} role="group" aria-label="仓库筛选">
        <div className={s.filters}>
          <div className={s.search} role="search">
            <SearchIcon size={16} />
            <input
              ref={searchInput}
              aria-label="搜索仓库"
              placeholder={
                local ? "搜索本地仓库或路径" : "搜索仓库、语言或描述"
              }
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setLimit(30);
              }}
            />
            {search && (
              <button
                type="button"
                className={c.clearSearch}
                aria-label="清除搜索"
                onClick={() => {
                  setSearch("");
                  setLimit(30);
                  searchInput.current?.focus();
                }}
              >
                <XIcon size={14} />
              </button>
            )}
          </div>
          <button
            className={s.button}
            aria-expanded={expanded}
            aria-controls="repo-options"
            onClick={() => setExpanded(!expanded)}
          >
            <FilterIcon size={15} />
            筛选{filtering ? " · 已启用" : ""}
          </button>
          {filtering && (
            <button
              className={s.linkButton}
              onClick={() => {
                clearFilters(defaultGrouping);
              }}
            >
              重置
            </button>
          )}
        </div>
        <div
          className={c.toolbar}
          id="repo-options"
          hidden={!expanded}
          role="group"
          aria-label="仓库分类"
        >
          <RepositoryFilterMenu
            className={c.visibility}
            label="可见性"
            value={access}
            options={
              local
                ? [...visibilityOptions, { value: "local", label: "本机导入" }]
                : visibilityOptions
            }
            onChange={(value) => {
              setAccess(value);
              setLimit(30);
            }}
          />
          <span className={c.label}>分组</span>
          <div className={c.modes} role="group" aria-label="分组方式">
            {modes.map((mode) => (
              <button
                key={mode}
                aria-pressed={mode === grouping}
                onClick={() => mode !== grouping && selectCategory(mode, "")}
              >
                {groupLabels[mode]}
              </button>
            ))}
          </div>
          {grouping !== "none" && (
            <RepositoryFilterMenu
              className={c.category}
              label="选择分类"
              value={category}
              options={categoryOptions}
              disabled={loading}
              onChange={(value) => selectCategory(grouping, value)}
            />
          )}
        </div>
      </div>
      {selection && root && (
        <CloneLocationDialog
          defaultRoot={root}
          repo={selection}
          onClose={() => setSelection(null)}
          onCloned={(row) => router.push("/local/" + row.id)}
        />
      )}
      <section
        key={grouping + ":" + category}
        className={`${c.catalog} page-enter`}
        aria-label={local ? "本地仓库列表" : "GitHub 仓库列表"}
      >
        <header>
          <span>
            <RepoIcon size={16} />
            仓库{source && <span className={s.count}>{matchCount}</span>}
          </span>
          <small>
            {local
              ? grouping !== "none"
                ? "组内按最近添加"
                : "最近添加在前"
              : "组内按最近推送"}
          </small>
        </header>
        {loading && <LoadingState label="正在读取仓库…" rows={3} />}
        {source && !matchCount && (
          <div className={s.empty}>
            <FileDirectoryIcon size={27} />
            <strong>
              {source.length
                ? "没有匹配的仓库"
                : local
                  ? "本机还没有克隆仓库"
                  : "当前账号没有可显示的仓库"}
            </strong>
            {local && !source.length && (
              <Link href="/">
                去 GitHub 仓库选择项目 <ArrowRightIcon size={13} />
              </Link>
            )}
            {source.length > 0 && (
              <button className={s.linkButton} onClick={() => clearFilters()}>
                清除筛选
              </button>
            )}
          </div>
        )}
        {page.map(({ group, visible }) => (
          <section
            key={group.name}
            aria-label={
              grouping === "none"
                ? group.name
                : groupLabels[grouping] + " " + group.name
            }
            className={c.group}
          >
            {grouping !== "none" && (
              <h2>
                <GroupIcon size={16} />
                {group.name}
                <span>{group.rows.length}</span>
              </h2>
            )}
            {visible.map((row) => (
              <RepositoryRow
                key={row.id}
                row={row}
                imported={lookup.get(row.id)}
                onClone={setSelection}
                disabled={!root}
              />
            ))}
          </section>
        ))}
        {matchCount > limit && (
          <button className={s.more} onClick={() => setLimit((n) => n + 30)}>
            显示更多仓库
          </button>
        )}
      </section>
    </>
  );
}

export function Dashboard({ local = false }: { local?: boolean }) {
  const account = useAccount();
  const library = useLibrary();
  const login = account.data?.login;
  const remote = useQuery({
    queryKey: ["github-repositories", login],
    queryFn: ({ signal }) => desktop<GitHubRepo[]>("/repositories", { signal }),
    enabled: !local && Boolean(login),
    staleTime: 60_000,
    retry: false,
  });
  const [refreshing, startRefresh] = useTransition();
  function refresh() {
    startRefresh(async () => {
      await library.refetch();
      if (!local) {
        const current = await account.refetch();
        if (current.data?.login && current.data.login === login)
          await remote.refetch();
      }
    });
  }
  const fetching =
    refreshing ||
    (local ? library.isLoading : account.isLoading || remote.isLoading);
  const showList = local || Boolean(login);
  const loading = local ? library.isPending : remote.isPending;
  const problem = local ? library.error : remote.error;
  return (
    <DockFrame>
      <div className={s.heading}>
        <div>
          <h1>{local ? "本地仓库" : "GitHub 仓库"}</h1>
        </div>
        <div className={s.headActions}>
          <button
            className={s.button}
            onClick={refresh}
            disabled={fetching}
            aria-label="刷新仓库列表"
          >
            <SyncIcon
              size={15}
              className={fetching ? "is-spinning" : undefined}
            />
            <span>{fetching ? "刷新中" : "刷新"}</span>
          </button>
          <Link className={s.primary} href={local ? "/import" : "/new"}>
            <PlusIcon size={16} />
            {local ? "导入仓库" : "新建仓库"}
            <LinkPending />
          </Link>
        </div>
      </div>
      {!local && account.isPending && (
        <LoadingState label="正在检查本机 GitHub 登录…" rows={3} />
      )}
      {!local && account.error && (
        <Problem message={account.error.message} retry={refresh} />
      )}
      {!local && account.data?.login === null && (
        <GitHubLogin disconnected={account.data.disconnected === true} />
      )}
      {showList && (
        <>
          {problem && <Problem message={problem.message} retry={refresh} />}
          {!local && library.error && (
            <Problem
              message={"未能读取本地仓库列表。" + library.error.message}
              retry={() => void library.refetch()}
            />
          )}
          <Suspense fallback={<LoadingState label="正在读取仓库…" rows={3} />}>
            <RepositoryList
              key={local ? "local" : login}
              local={local}
              source={local ? library.data?.items : remote.data}
              checkouts={library.data?.items}
              root={library.data?.root}
              loading={loading}
            />
          </Suspense>
        </>
      )}
    </DockFrame>
  );
}
