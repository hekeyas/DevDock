"use client";

import type { GraphTarget } from "./ProjectMap";
import { usePathname } from "next/navigation";
import { AgentTaskReport, type TaskContext } from "./AgentTask";
import { AgentTrace, type Trace } from "./AgentTrace";
import { AgentProgress } from "./AgentProgress";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useWorkbench, type AgentPage } from "@/components/WorkbenchContext";
import type { RepositoryDraft } from "./RepositoryAgent";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  SearchIcon,
  HubotIcon,
  GitCommitIcon,
  RocketIcon,
  SyncIcon,
  ArrowUpIcon,
  PlusIcon,
  CommentIcon,
  HistoryIcon,
  FileDiffIcon,
  FileCodeIcon,
  SparkleFillIcon,
  BookIcon,
  ArrowUpRightIcon,
} from "@primer/octicons-react";
import {
  desktop,
  sendDesktop,
  useAccount,
  useLibrary,
  type Account,
  type Checkout,
  type GitHubRepo,
} from "@/lib/api/desktop";
import { LoadingState } from "@/components/LoadingState";
import { CloneLocationDialog } from "./CloneLocationDialog";
import { RepositoryFilterMenu as Menu } from "./RepositoryFilterMenu";
import { Problem } from "./DockFrame";
import { MarkdownPreview } from "./ReadmeEditor";
import s from "./Dock.module.css";
import { AgentModel } from "./AgentModel";
import { AgentDelivery } from "./AgentDelivery";
import { AgentPreview, type Preview } from "./AgentPreview";
import {
  AnswerSources,
  SourceSearch,
  type RetrievalResult,
} from "./AgentRetrieval";
import a from "./AgentConsole.module.css";

interface Handoff {
  repo_id: number;
  task: string;
  source_page: string;
  file: string | null;
}
type QueuedHandoff = Handoff & {
  account: string;
  origin: string;
  position: number;
};
interface Operation {
  kind: string;
  target?: string;
  value?: string;
  visibility?: string;
  id?: number;
  ref?: string;
  expected?: string;
  href?: string;
  draft?: RepositoryDraft;
  handoff?: Handoff;
}
interface Reply {
  reply: string;
  facts?: string[];
  action?: Operation | null;
  files?: string[];
  changed?: string[];
  patch?: string;
  proposal?: string | null;
  reports?: string[];
  applied?: boolean;
  workflow?:
    | "none"
    | "review"
    | "test"
    | "commit"
    | "push"
    | "commit_push"
    | "deploy";
  origin?: { chat: string; position: number };
  remember?: string;
  candidate?: string;
  accepted?: boolean;
  context?: TaskContext & {
    page: string;
    recent: number;
    retrieval?: RetrievalResult;
    trace?: Trace;
    graph?: { label: string; path: string; line: number };
    summary: string;
    branch?: string;
    commit?: string;
    calls?: { tool: string; ok: boolean }[];
    delegation?: {
      repo: string;
      map?: TaskContext["map"];
      files?: string[];
      calls?: { tool: string; ok: boolean }[];
    };
    guides?: string[];
    memories?: string[];
    instructions?: string;
    files?: string[];
  };
}
type Turn = {
  role: "user" | "assistant";
  text: string;
  result?: Reply;
  page?: string;
  version?: string;
};
type AgentMessage = {
  message: string;
  page: string;
  version: string;
  repoId?: number;
  account: string;
  activeFile?: string | null;
  sourcePage?: string;
  graph?: GraphTarget;
  handoff?: QueuedHandoff;
};

function requestContext(args: AgentMessage) {
  return {
    message: args.message,
    page: args.page,
    version: args.version,
    active_file: args.activeFile,
    graph_node: args.graph?.node,
    graph_version: args.graph?.version,
    graph_feature: args.graph?.feature,
    graph_revision: args.graph?.revision,
    graph_area: args.graph?.area,
    origin_chat: args.handoff?.origin,
    origin_position: args.handoff?.position,
    source_page: args.handoff?.source_page ?? args.sourcePage,
  };
}

function OperationButton({
  op,
  position,
  page,
  version,
  chatId,
}: {
  op: Operation;
  position: number;
  chatId: string;
  page: string;
  version: string;
}) {
  const router = useRouter(),
    client = useQueryClient(),
    library = useLibrary();
  const { openProject, revealDocument } = useWorkbench();
  const [dialog, setDialog] = useState<"root" | GitHubRepo | null>(null);
  const remote = op.kind === "clone";
  const run = useMutation({
    mutationFn: async () => {
      await sendDesktop("/agents/check-tool", { page, version, tool: op.kind });
      if (location.pathname !== page)
        throw new Error("页面已经切换，请使用当前页面的操作。");
      if (
        ![
          "project_agent",
          "handoff_project",
          "clone_root",
          "clone",
          "switch",
          "pull",
        ].includes(op.kind)
      )
        revealDocument();
      const base = "/checkouts/" + op.id;
      switch (op.kind) {
        case "navigate":
        case "agent_settings":
          if (op.href) router.push(op.href);
          return;
        case "draft_repo":
        case "preview_readme":
          if (
            window.dispatchEvent(
              new CustomEvent("devdock-repository-form", {
                detail: op,
                cancelable: true,
              }),
            )
          )
            throw new Error("请先打开已登录的仓库创建表单。");
          return op.kind === "draft_repo" ? "草稿已填入" : "已打开 README 预览";
        case "file_diff":
          router.push(
            "/local/" +
              op.id +
              "/editor?file=" +
              encodeURIComponent(op.value ?? ""),
          );
          window.dispatchEvent(
            new CustomEvent("devdock-git-view", { detail: "changes" }),
          );
          return;
        case "changes":
        case "history":
          if (!page.endsWith("/editor") && page !== "/local/" + op.id)
            router.push("/local/" + op.id);
          window.dispatchEvent(
            new CustomEvent("devdock-git-view", { detail: op.kind }),
          );
          return;
        case "clone_root":
          setDialog("root");
          return;
        case "clone":
          if (!op.target) {
            router.push("/import?source=github");
            return;
          }
          setDialog(
            await desktop<GitHubRepo>(
              "/repositories/lookup?address=" + encodeURIComponent(op.target),
            ),
          );
          return;
        case "import_local":
          if (!op.target) {
            router.push("/import");
            return;
          }
          {
            const row = await sendDesktop<Checkout>("/checkouts/import", {
              directory: op.target,
            });
            await client.invalidateQueries({ queryKey: ["checkouts"] });
            router.push("/local/" + row.id);
            return;
          }
        case "switch":
          await sendDesktop(base + "/branch", {
            ref: op.ref,
            expected: op.expected,
          });
          break;
        case "pull":
          await desktop(base + "/pull", { method: "POST" });
          break;
        case "create":
          router.push(
            "/new?" +
              new URLSearchParams({
                name: op.target ?? "",
                description: op.value ?? "",
                visibility: op.visibility ?? "private",
              }),
          );
          return;
        case "account":
          router.push("/settings#github");
          return;
        case "list_github":
        case "list_local":
          router.push(
            (op.kind === "list_local" ? "/local" : "/") +
              "?q=" +
              encodeURIComponent(op.value ?? ""),
          );
          return;
        case "project_agent":
          if (op.id === undefined) throw new Error("请先选择本地仓库。");
          openProject(op.id);
          return;
        case "handoff_project": {
          const handoff = op.handoff;
          if (
            !handoff ||
            handoff.repo_id !== op.id ||
            handoff.source_page !== page
          )
            throw new Error("任务与当前仓库不匹配，请重新发送。");
          client.setQueryData<QueuedHandoff>(["project-handoff", op.id], {
            ...handoff,
            origin: chatId,
            position,
            account:
              client.getQueryData<Account>(["github-account"])?.login ?? "",
          });
          openProject(handoff.repo_id);
          return "已交给项目 Agent";
        }
        case "open_editor":
          router.push("/local/" + op.id + "/editor");
          return;
        case "open_repo":
          router.push("/local/" + op.id);
          return;
        default:
          throw new Error("无法识别此操作。");
      }
      await Promise.all(
        [["checkout", op.id], ["changes", op.id], ["checkouts"]].map(
          (queryKey) => client.invalidateQueries({ queryKey }),
        ),
      );
      return op.kind === "switch" ? "已切换到 " + op.value : "拉取完成。";
    },
    retry: false,
  });
  const labels: Record<string, string> = {
    navigate: "前往页面",
    agent_settings: "打开 Agent 配置",
    draft_repo: "将草稿填入表单",
    preview_readme: "预览当前 README",
    file_diff: "在编辑器查看差异",
    changes: "查看工作区更改",
    history: "查看提交图",
    clone_root: "选择默认克隆目录",
    clone: "选择克隆位置",
    import_local: "导入本地仓库",
    switch: "切换到 " + op.value,
    pull: "拉取更新",
    create: "填写新建仓库信息",
    account: "打开账号设置",
    list_local: "查看本地仓库",
    list_github: "查看 GitHub 仓库",
    project_agent: "打开项目 Agent",
    handoff_project: "交给项目 Agent",
    open_editor: "打开编辑器",
    open_repo: "打开本地仓库",
  };
  return (
    <div className={a.operation}>
      {op.draft && (
        <details>
          <summary>查看建议 · {op.draft.name}</summary>
          <p>{op.draft.description}</p>
          <MarkdownPreview source={op.draft.readme} />
        </details>
      )}
      {op.target && <code>{op.target}</code>}
      <button
        type="button"
        className={s.button}
        disabled={
          run.isPending ||
          Boolean(run.data) ||
          ((remote || op.kind === "clone_root") && !library.data)
        }
        onClick={() => run.mutate()}
      >
        {run.isPending && <SyncIcon size={14} className="is-spinning" />}
        {run.data || labels[op.kind]}
      </button>
      {run.error && <Problem message={run.error.message} />}
      {(remote || op.kind === "clone_root") && library.error && (
        <Problem
          message={library.error.message}
          retry={() => void library.refetch()}
        />
      )}
      {dialog && library.data && (
        <CloneLocationDialog
          defaultRoot={library.data.root}
          repo={dialog === "root" ? undefined : dialog}
          onClose={() => setDialog(null)}
          onCloned={(row) => router.push("/local/" + row.id)}
        />
      )}
    </div>
  );
}

function ProjectChanges({
  preview,
  id,
  result,
  version,
  chatId,
  position,
}: {
  id: number;
  result: Reply;
  preview: (value: Preview) => void;
  chatId: string;
  position: number;
  version: string;
}) {
  const client = useQueryClient();
  const write = useMutation({
    mutationFn: () =>
      sendDesktop<{ applied: string[] }>("/checkouts/" + id + "/agent/apply", {
        proposal: result.proposal,
        chat_id: chatId,
        position,
        version,
      }),
    onSuccess: async () => {
      void client.invalidateQueries({ queryKey: ["chat-detail", id, chatId] });
      client.setQueryData(["graph-target", id], null);
      if (result.origin)
        void client.invalidateQueries({ queryKey: ["chat-detail"] });
      await Promise.all(
        [
          ["checkout", id],
          ["changes", id],
          ["file-diff", id],
          ["project-map", id],
        ].map((queryKey) => client.invalidateQueries({ queryKey })),
      );
    },
    retry: false,
  });
  const { revealDocument } = useWorkbench();
  const file = result.changed?.[0] ?? "";
  const lines = result.patch?.split("\n") ?? [];
  const added = lines.filter(
    (line) => line.startsWith("+") && !line.startsWith("+++ "),
  ).length;
  const removed = lines.filter(
    (line) => line.startsWith("-") && !line.startsWith("--- "),
  ).length;
  return (
    <>
      {result.proposal && (
        <div className={a.proposal}>
          <button
            type="button"
            className={a.patch}
            onClick={() =>
              preview({
                kind: "patch",
                files: result.changed ?? [],
                patch: result.patch ?? "",
              })
            }
          >
            <FileDiffIcon size={18} />
            <span>查看补丁 · {result.changed?.length ?? 0} 个文件</span>
            <b>+{added}</b>
            <em>−{removed}</em>
          </button>
          {result.applied || write.isSuccess ? (
            <div className={a.operation}>
              <span role="status">已应用到工作区</span>
              <Link
                onNavigate={revealDocument}
                href={
                  "/local/" + id + "/editor?file=" + encodeURIComponent(file)
                }
              >
                在编辑器查看更改
              </Link>
            </div>
          ) : (
            <button
              type="button"
              className={s.primary}
              disabled={write.isPending}
              onClick={() => write.mutate()}
            >
              {write.isPending ? "正在应用…" : "应用修改"}
            </button>
          )}
          {write.error && <Problem message={write.error.message} />}
        </div>
      )}
    </>
  );
}

interface Chat {
  id: string;
  title: string;
  revision: number;
}
type Flags = { read: boolean; suggest: boolean };
interface Detail extends Chat {
  turns: Turn[];
  flags: Flags;
}

function ContextDetails({
  preview,
  result,
  id,
  chat,
  position,
}: {
  result: Reply;
  preview: (value: Preview) => void;
  id?: number;
  chat: string;
  position: number;
}) {
  const client = useQueryClient();
  const accept = useMutation({
    mutationFn: () =>
      desktop("/checkouts/" + id + "/agent/memories/" + chat + "/" + position, {
        method: "POST",
      }),
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ["project-prefs", id] }),
        client.invalidateQueries({ queryKey: ["chat-detail", id, chat] }),
      ]),
  });
  const c = result.context;
  const files = c?.files ?? result.files ?? [];
  const count = files.length || c?.delegation?.files?.length;
  function openFile(path: string, line?: number) {
    return (
      <button
        className={a.openFile}
        type="button"
        key={path}
        title={path}
        onClick={() => preview({ kind: "source", path, line })}
      >
        <FileCodeIcon size={15} />
        <span>
          {path}
          {line ? " · L" + line : ""}
        </span>
      </button>
    );
  }
  return (
    <>
      {id !== undefined && c?.retrieval && (
        <AnswerSources result={c.retrieval} preview={preview} />
      )}
      {(c || files.length > 0) && (
        <details className={a.readFiles}>
          <summary>
            本次上下文{count ? " · 已读 " + count + " 个文件" : ""}
            {c?.calls?.length ? " · " + c.calls.length + " 次调用" : ""}
          </summary>
          {id !== undefined && c?.graph && openFile(c.graph.path, c.graph.line)}
          {files.map((path) =>
            id === undefined ? <code key={path}>{path}</code> : openFile(path),
          )}
          {c && (
            <>
              <p>
                {c.page} · 最近 {c.recent} 轮对话
                {c.branch ? " · " + c.branch : ""} {c.commit?.slice(0, 8)}
              </p>
              {c.graph && (
                <p>
                  图节点 · {c.graph.label}（{c.graph.path}:{c.graph.line}）
                </p>
              )}
              {c.calls?.length ? (
                <p>
                  工具调用 ·{" "}
                  {c.calls
                    .map((call) => call.tool + (call.ok ? "" : "（失败）"))
                    .join(" → ")}
                </p>
              ) : null}
              {c.delegation && (
                <div>
                  <p>项目调查 · {c.delegation.repo}</p>
                  {!!c.delegation.map?.tasks.length && (
                    <p>
                      相关功能 ·{" "}
                      {c.delegation.map.tasks.map((t) => t.title).join("、")}
                    </p>
                  )}
                  {c.delegation.calls?.map((call, i) => (
                    <code key={i}>
                      {call.tool}
                      {call.ok ? "" : "（失败）"}
                    </code>
                  ))}
                  {c.delegation.files?.map((path) => (
                    <code key={path}>{path}</code>
                  ))}
                </div>
              )}
              {c.summary && <p>会话摘要 · {c.summary}</p>}
              {c.instructions && <p>项目指引 · {c.instructions}</p>}
              {c.guides?.map((v) => (
                <code key={v}>指引 · {v}</code>
              ))}
              {c.memories?.map((v, i) => (
                <p key={i}>记忆 · {v}</p>
              ))}
            </>
          )}
        </details>
      )}
      {result.remember && <small>已记入项目 · {result.remember}</small>}
      {id !== undefined && result.candidate && (
        <div className={a.operation}>
          <span>建议记住 · {result.candidate}</span>
          <button
            className={s.button}
            disabled={accept.isPending || accept.isSuccess || result.accepted}
            onClick={() => accept.mutate()}
          >
            {accept.isSuccess || result.accepted ? "已记住" : "存入项目记忆"}
          </button>
        </div>
      )}
      {accept.error && <Problem message={accept.error.message} />}
    </>
  );
}

function ScopedConsole({
  focused,
  id,
  page: ws,
  visible,
}: {
  id?: number;
  page: AgentPage;
  visible: boolean;
  focused: boolean;
}) {
  const client = useQueryClient(),
    account = useAccount();
  const onMap = usePathname() === "/local/" + id + "/map";
  const target = useQuery<GraphTarget | null>({
    queryKey: ["graph-target", id],
    queryFn: () => null,
    enabled: false,
  }).data;
  const { revealDocument } = useWorkbench();
  const input = useRef<HTMLTextAreaElement>(null);
  const root = useRef<HTMLDivElement>(null);
  const [historyOpen, setHistoryOpen] = useState(true);
  const [preview, setPreview] = useState<Preview>();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const thread = useRef<HTMLDivElement>(null);
  const owner = id ?? "workbench:" + (account.data?.login ?? "");
  const suffix = id === undefined ? "" : "?repo_id=" + id;
  const listKey = ["chat-list", owner];
  const list = useQuery({
    queryKey: listKey,
    queryFn: () => desktop<Chat[]>("/agents/chats" + suffix),
    enabled: visible && (id !== undefined || !!account.data),
    retry: false,
  });
  const [selected, setSelected] = useState<string | null>(null);
  const linkedChat = useRef<string | null>(null);
  useEffect(() => {
    if (id !== undefined && visible && location.pathname.endsWith("/agent")) {
      const target = new URLSearchParams(location.search).get("chat");
      if (
        target &&
        linkedChat.current !== target &&
        /^[0-9a-f]{32}$/.test(target)
      ) {
        linkedChat.current = target;
        setSelected(target);
      }
    }
  }, [id, visible]);
  const chatId = selected ?? list.data?.[0]?.id ?? "";
  const detail = useQuery({
    queryKey: ["chat-detail", owner, chatId],
    queryFn: () => desktop<Detail>("/agents/chats/" + chatId + suffix),
    enabled: !!chatId && (visible || id !== undefined),
    retry: false,
  });
  const [newFlags, setNewFlags] = useState<Flags>({
    read: true,
    suggest: true,
  });
  const flags = detail.data?.flags ?? newFlags;
  const flagUpdate = useMutation({
    mutationFn: ({ chat, values }: { chat: string; values: Flags }) =>
      sendDesktop<Flags>(
        "/checkouts/" + id + "/agent/chats/" + chat + "/flags",
        values,
        "PUT",
      ),
    onSuccess: (values, { chat }) =>
      client.setQueryData<Detail>(["chat-detail", owner, chat], (old) =>
        old ? { ...old, flags: values } : old,
      ),
  });
  function setFlags(values: Flags) {
    if (chatId) flagUpdate.mutate({ chat: chatId, values });
    else setNewFlags(values);
  }
  const turns = detail.data?.turns ?? [];
  const ready = Boolean(
    ws.skill &&
    !ws.loading &&
    !ws.error &&
    list.data &&
    (!chatId || detail.data),
  );
  const scope = id === undefined ? "工作台 Agent" : "项目 Agent";
  const queued = useQuery<QueuedHandoff | null>({
    queryKey: ["project-handoff", id],
    queryFn: async () => null,
    initialData: null,
    enabled: false,
  }).data;
  const text = drafts[chatId] ?? "";
  const setText = (value: string) =>
    setDrafts((old) => ({ ...old, [chatId]: value }));
  useEffect(() => {
    if (!visible) return;
    const node = root.current!;
    function outside(event: Event) {
      node
        .querySelectorAll<HTMLDetailsElement>("details[data-menu][open]")
        .forEach((el) => {
          if (!el.contains(event.target as Node)) el.open = false;
        });
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [visible]);
  function composerMessage(version: string): AgentMessage {
    return {
      message: text.trim(),
      page: ws.path,
      version,
      repoId: id,
      account: id === undefined ? (account.data?.login ?? "") : "",
      graph: onMap ? (target ?? undefined) : undefined,
      sourcePage:
        id !== undefined && !location.pathname.endsWith("/agent")
          ? location.pathname
          : undefined,
      activeFile: location.pathname.endsWith("/editor")
        ? new URLSearchParams(location.search).get("file")
        : undefined,
    };
  }
  const lookup = useMutation({
    mutationFn: (args: AgentMessage) =>
      sendDesktop<RetrievalResult>(
        "/checkouts/" + args.repoId + "/agent/retrieve",
        requestContext(args),
      ),
    onError: (error) => {
      if (error.message.includes("技能已更新")) ws.reload();
    },
  });
  const { reset: resetLookup } = lookup;
  const [runId, setRunId] = useState("");
  const ask = useMutation({
    mutationFn: async (args: AgentMessage) => {
      const run = crypto.randomUUID();
      setRunId(run);
      let current: Chat | undefined = detail.data;
      if (!current) {
        current = await desktop<Chat>("/agents/chats" + suffix, {
          method: "POST",
        });
        client.setQueryData(["chat-detail", owner, current.id], {
          ...current,
          turns: [],
          flags,
        });
        client.setQueryData<Chat[]>(listKey, (old) => [
          current!,
          ...(old ?? []),
        ]);
        if (id !== undefined && (!flags.read || !flags.suggest))
          await sendDesktop(
            "/checkouts/" + id + "/agent/chats/" + current.id + "/flags",
            flags,
            "PUT",
          );
        const createdId = current.id;
        if (!args.handoff)
          setDrafts((old) => ({ ...old, "": "", [createdId]: old[""] ?? "" }));
        setSelected(createdId);
      }
      const result = await sendDesktop<Reply>(
        id === undefined ? "/agents/workbench" : "/checkouts/" + id + "/agent",
        {
          chat_id: current.id,
          revision: current.revision,
          ...requestContext(args),
          use_memory: flags.read,
          suggest_memory: flags.suggest,
        },
        "POST",
        run,
      );
      return { result, current };
    },
    retry: false,
    onSuccess: ({ result, current }, { message, page, version, handoff }) => {
      if (handoff)
        void client.invalidateQueries({
          queryKey: [
            "chat-detail",
            "workbench:" + handoff.account,
            handoff.origin,
          ],
        });
      const meta = {
        ...current,
        title: current.revision ? current.title : message.slice(0, 40),
        revision: current.revision + 1,
      };
      client.setQueryData<Detail>(
        ["chat-detail", owner, current.id],
        (old) => ({
          ...meta,
          flags: old?.flags ?? flags,
          turns: [
            ...(old?.turns ?? []),
            { role: "user", text: message },
            { role: "assistant", text: result.reply, result, page, version },
          ],
        }),
      );
      client.setQueryData<Chat[]>(listKey, (old) => [
        meta,
        ...(old ?? []).filter((c) => c.id !== current.id),
      ]);
      if (result.remember)
        void client.invalidateQueries({ queryKey: ["project-prefs", id] });
      if (!handoff)
        setDrafts((old) =>
          old[current.id]?.trim() === message
            ? { ...old, [current.id]: "" }
            : old,
        );
    },
    onError: (error) => {
      if (error.message.includes("会话已有新消息")) void detail.refetch();
      if (error.message.includes("技能已更新")) ws.reload();
    },
  });
  const skillVersion = ws.skill?.version;
  const canReview = ws.skill?.tools.some(
    (tool) => tool.id === "project_review",
  );
  const { mutate, isPending } = ask;
  useEffect(() => {
    resetLookup();
  }, [
    resetLookup,
    chatId,
    text,
    target,
    id,
    ws.path,
    skillVersion,
    isPending,
    onMap,
  ]);
  const locating = id !== undefined && !isPending && !lookup.isIdle;
  const draft = isPending && !ask.variables.handoff ? "" : text;
  useLayoutEffect(() => {
    if (!visible) return;
    const el = input.current!;
    function autosize() {
      el.style.height = "auto";
      el.style.height = el.scrollHeight + 2 + "px";
    }
    autosize();
    let width = el.clientWidth;
    const observer = new ResizeObserver(() => {
      if (width === el.clientWidth) return;
      width = el.clientWidth;
      autosize();
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [draft, visible]);
  useEffect(() => {
    if (
      id === undefined ||
      !ready ||
      !skillVersion ||
      isPending ||
      !queued ||
      ws.path !== "/local/" + id + "/agent"
    )
      return;
    const queueKey = ["project-handoff", id];
    const next = client.getQueryData<QueuedHandoff | null>(queueKey);
    if (!next || next.repo_id !== id) return;
    client.setQueryData(queueKey, null);
    mutate({
      message: next.task,
      page: ws.path,
      version: skillVersion,
      repoId: id,
      account: "",
      activeFile: next.file,
      handoff: next,
    });
  }, [id, ready, skillVersion, isPending, queued, ws.path, client, mutate]);
  useLayoutEffect(() => {
    if (!visible || (!turns.length && !isPending && !locating)) return;
    const log = thread.current!;
    // Keep the latest message in view on resize unless the reader scrolled up.
    let atEnd = true;
    function onScroll() {
      atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
    }
    function follow() {
      if (atEnd) log.scrollTop = log.scrollHeight;
    }
    follow();
    const observer = new ResizeObserver(follow);
    observer.observe(log);
    if (log.lastElementChild) observer.observe(log.lastElementChild);
    log.addEventListener("scroll", onScroll);
    return () => {
      observer.disconnect();
      log.removeEventListener("scroll", onScroll);
    };
  }, [chatId, turns.length, isPending, visible, locating, lookup.status]);
  function choose(next: string) {
    if (ask.isPending || next === chatId) return;
    setSelected(next);
    if (!next) setNewFlags({ read: true, suggest: true });
    ask.reset();
    setPreview(undefined);
    input.current?.focus();
  }
  const hasChats = !!list.data?.length;
  const history = hasChats && focused && historyOpen;
  const presets =
    id === undefined
      ? [
          "列出我的本地仓库",
          "最近有哪些项目有未提交的改动？",
          "帮我起草一个新仓库的 README",
        ]
      : onMap && target
        ? [
            "这个功能依赖什么，又会影响哪些流程？",
            "沿着上下游查一遍，有哪些边界情况还没测？",
            "补充缺失的测试，并在副本中运行",
          ]
        : [
            "这个项目从哪里启动？",
            "梳理主要功能和它们的关系",
            "审阅工作区改动，并运行相关测试",
          ];
  return (
    <div
      ref={root}
      className={a.embedded}
      data-preview={!!preview || undefined}
      onKeyDown={(e) => {
        if (e.key !== "Escape" || e.defaultPrevented) return;
        const menu = root.current?.querySelector<HTMLDetailsElement>(
          "details[data-menu][open]",
        );
        if (menu) {
          menu.open = false;
          menu.querySelector("summary")?.focus();
          e.preventDefault();
        } else if (preview) {
          setPreview(undefined);
          e.preventDefault();
        }
      }}
    >
      {history && (
        <aside className={a.history} aria-label="历史会话">
          <button
            className={a.newChat}
            disabled={ask.isPending || !chatId}
            onClick={() => choose("")}
          >
            <PlusIcon />
            新对话
          </button>
          <h3>历史会话</h3>
          {list.data?.map((c) => (
            <button
              key={c.id}
              aria-current={chatId === c.id ? "true" : undefined}
              disabled={ask.isPending}
              title={c.title}
              onClick={() => choose(c.id)}
            >
              <CommentIcon />
              <span>{c.title || "新对话"}</span>
              {drafts[c.id] && <small>草稿</small>}
            </button>
          ))}
        </aside>
      )}
      <div className={a.main}>
        <div className={a.chatTools}>
          {hasChats && focused && (
            <button
              className={a.historyToggle}
              title={history ? "收起历史会话" : "展开历史会话"}
              aria-label={history ? "收起历史会话" : "展开历史会话"}
              aria-expanded={history}
              onClick={() => setHistoryOpen((v) => !v)}
            >
              <HistoryIcon size={18} />
            </button>
          )}
          {hasChats && (
            <Menu
              className={a.chatMenu}
              label="会话"
              value={chatId}
              options={[
                ...(!chatId ? [{ value: "", label: "新对话" }] : []),
                ...(list.data ?? []).map((c) => ({
                  value: c.id,
                  label: c.title || "新对话",
                })),
              ]}
              disabled={ask.isPending}
              onChange={choose}
            />
          )}
          {chatId && (
            <button
              className={a.quickNew}
              aria-label="新对话"
              title="新对话"
              disabled={ask.isPending}
              onClick={() => choose("")}
            >
              <PlusIcon size={17} />
              新对话
            </button>
          )}
          {id !== undefined && (
            <details data-menu>
              <summary>记忆</summary>
              <div>
                <label>
                  <input
                    type="checkbox"
                    checked={flags.read}
                    disabled={flagUpdate.isPending || ask.isPending}
                    onChange={(e) =>
                      setFlags({ ...flags, read: e.target.checked })
                    }
                  />
                  引用项目记忆
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={flags.suggest}
                    disabled={flagUpdate.isPending || ask.isPending}
                    onChange={(e) =>
                      setFlags({ ...flags, suggest: e.target.checked })
                    }
                  />
                  提出记忆建议
                </label>
                <Link
                  onNavigate={revealDocument}
                  href={"/settings?tab=projects&repo=" + id}
                >
                  管理项目记忆
                </Link>
              </div>
            </details>
          )}
        </div>
        {flagUpdate.error && <Problem message={flagUpdate.error.message} />}
        {list.error && (
          <Problem
            message={list.error.message}
            retry={() => void list.refetch()}
          />
        )}
        {detail.error && (
          <Problem
            message={detail.error.message}
            retry={() => void detail.refetch()}
          />
        )}
        {visible &&
          (!list.data || (chatId && !detail.data)) &&
          !list.error &&
          !detail.error && <LoadingState label="正在读取会话…" />}
        <div
          className={a.thread}
          ref={thread}
          role="log"
          aria-label={scope + " 对话"}
        >
          {!turns.length &&
            !locating &&
            ready &&
            !ask.isPending &&
            !ask.error && (
              <div className={a.welcome}>
                <div className={a.spark}>
                  <SparkleFillIcon size={26} />
                </div>
                <h2>
                  {id === undefined
                    ? "今天，从哪儿开工？"
                    : onMap && target
                      ? target.label
                      : "这次想完成什么？"}
                </h2>
                <p>
                  {id === undefined
                    ? "找仓库、查改动，或准备一个新项目。"
                    : "说说目标，我会查图谱、读代码，改好再请你过目。"}
                </p>
                <div>
                  {presets.map((p) => (
                    <button
                      key={p}
                      onClick={() => {
                        setText(p);
                        input.current?.focus();
                      }}
                    >
                      {p}
                      <ArrowUpRightIcon size={16} />
                    </button>
                  ))}
                </div>
              </div>
            )}
          {turns.map((turn, i) => (
            <article
              key={chatId + ":" + i}
              className={turn.role === "user" ? a.user : a.answer}
            >
              {turn.role === "user" ? (
                <p>{turn.text}</p>
              ) : (
                <>
                  <div className={a.agentLabel}>
                    <HubotIcon size={16} />
                    {scope}
                  </div>
                  <MarkdownPreview source={turn.text} />
                  {turn.result?.context?.trace && (
                    <AgentTrace trace={turn.result.context.trace} />
                  )}
                  {turn.result?.context && (
                    <AgentTaskReport
                      context={turn.result.context}
                      changed={!!turn.result.changed?.length}
                    />
                  )}
                  {turn.result && (
                    <ContextDetails
                      preview={setPreview}
                      result={turn.result}
                      id={id}
                      chat={chatId}
                      position={Math.floor(i / 2) + 1}
                    />
                  )}
                  {Boolean(
                    turn.result?.facts?.length || turn.result?.reports?.length,
                  ) && (
                    <details className={a.readFiles}>
                      <summary>执行详情</summary>
                      {turn.result?.facts?.map((item, index) => (
                        <p key={index}>{item}</p>
                      ))}
                      {turn.result?.reports?.map((report, index) => (
                        <p key={index}>{report}</p>
                      ))}
                    </details>
                  )}
                  {turn.result?.action &&
                    (turn.page === ws.path &&
                    turn.version === ws.skill?.version &&
                    ready ? (
                      <OperationButton
                        chatId={chatId}
                        position={Math.floor(i / 2) + 1}
                        op={turn.result.action}
                        page={turn.page!}
                        version={turn.version!}
                      />
                    ) : (
                      <small>此操作属于先前的页面上下文。</small>
                    ))}
                  {id !== undefined && turn.result && (
                    <ProjectChanges
                      preview={setPreview}
                      chatId={chatId}
                      position={Math.floor(i / 2) + 1}
                      id={id}
                      result={turn.result}
                      version={turn.version ?? ""}
                    />
                  )}
                  {id !== undefined &&
                    turn.result?.workflow === "deploy" &&
                    (!turn.result.proposal || turn.result.applied) && (
                      <Link
                        href={"/local/" + id + "?view=deploy"}
                        className={s.button}
                        onNavigate={revealDocument}
                      >
                        <RocketIcon size={16} /> 打开 AI 部署
                      </Link>
                    )}
                  {id !== undefined &&
                    skillVersion &&
                    canReview &&
                    turn.result &&
                    turn.result.workflow !== "deploy" &&
                    (turn.result.applied ||
                      (!turn.result.proposal &&
                        turn.result.workflow &&
                        turn.result.workflow !== "none")) && (
                      <AgentDelivery
                        id={id}
                        chatId={chatId}
                        onDebug={
                          !text.trim() && !isPending
                            ? (report) => {
                                setText(
                                  "请根据这次检查结果定位问题，给出修复补丁。\n\n" +
                                    report.slice(-3800),
                                );
                                input.current?.focus();
                              }
                            : undefined
                        }
                        position={Math.floor(i / 2) + 1}
                        version={skillVersion}
                        expanded={
                          i === turns.length - 1 &&
                          (!turn.result.applied ||
                            !turn.result.reports?.length ||
                            turn.result.reports.length === 1)
                        }
                        preview={setPreview}
                      />
                    )}
                </>
              )}
            </article>
          ))}

          {ask.isPending && (
            <>
              <article className={a.user}>
                <p>{ask.variables.message}</p>
              </article>
              <div className={a.progress}>
                <AgentProgress compact runId={runId} />
              </div>
            </>
          )}
          {!locating && ask.error && runId && id !== undefined && (
            <AgentProgress key={runId} compact failed runId={runId} />
          )}
          {!locating && ask.error && (
            <Problem
              message={ask.error.message}
              retry={
                ready && ask.variables?.page === ws.path && skillVersion
                  ? () =>
                      ask.mutate({ ...ask.variables!, version: skillVersion })
                  : undefined
              }
            />
          )}
          {locating && (
            <SourceSearch
              preview={setPreview}
              result={lookup.data}
              error={lookup.error}
              close={resetLookup}
            />
          )}
        </div>
        {ws.error && <Problem message={ws.error} retry={ws.reload} />}
        <form
          className={a.composer}
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim() && !ask.isPending && ready && ws.skill)
              ask.mutate(composerMessage(ws.skill.version));
          }}
        >
          {onMap && target && (
            <small className={a.target}>
              {target.feature ? "当前功能" : "当前节点"} · {target.label}{" "}
              <button
                type="button"
                onClick={() => client.setQueryData(["graph-target", id], null)}
              >
                移除
              </button>
            </small>
          )}
          <textarea
            ref={input}
            aria-label={
              id === undefined
                ? "让 Agent 操作 DevDock"
                : "让 Agent 阅读或修改这个项目"
            }
            value={draft}
            maxLength={4000}
            rows={2}
            disabled={ask.isPending || !list.data}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing &&
                e.keyCode !== 229 &&
                (!matchMedia("(pointer: coarse)").matches ||
                  e.ctrlKey ||
                  e.metaKey)
              ) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder={
              !list.data
                ? list.error
                  ? "会话读取失败，请重试"
                  : "正在读取会话…"
                : ask.isPending
                  ? "正在处理…"
                  : id === undefined
                    ? "问问工作台，或描述你想做的事…"
                    : "描述目标，或告诉我怎样才算完成…"
            }
          />
          <div className={a.composeTools}>
            <details className={a.popover} data-menu>
              <summary
                aria-label="当前上下文与可用工具"
                title="当前上下文与可用工具"
              >
                <BookIcon size={18} />
              </summary>
              <div>
                <b>{ws.skill?.title ?? scope}</b>
                <small>{ws.skill?.description}</small>
                <div className={a.chips}>
                  {ws.skill?.tools
                    .filter(
                      (t) =>
                        t.agent ===
                        (id === undefined ? "workbench" : "project"),
                    )
                    .map((t) => (
                      <span key={t.id}>{t.label}</span>
                    ))}
                </div>
              </div>
            </details>
            <AgentModel id={id} visible={visible} disabled={ask.isPending} />
            {id !== undefined && (
              <button
                className={a.delivery}
                type="button"
                aria-label="定位源码"
                title={
                  text.trim()
                    ? "在本地检索源码，不调用模型"
                    : "先输入问题或关键词，再定位源码"
                }
                disabled={
                  !text.trim() || lookup.isPending || ask.isPending || !ready
                }
                onClick={() => {
                  if (skillVersion)
                    lookup.mutate(composerMessage(skillVersion));
                }}
              >
                <SearchIcon size={17} />
                <span>定位源码</span>
              </button>
            )}
            {id !== undefined && canReview && (
              <button
                className={a.delivery}
                type="button"
                aria-label="测试与提交"
                title="检查工作区、运行测试、提交或推送"
                disabled={ask.isPending || !ready}
                onClick={() => {
                  if (skillVersion)
                    ask.mutate({
                      message: "/测试与提交",
                      page: ws.path,
                      version: skillVersion,
                      repoId: id,
                      account: "",
                    });
                }}
              >
                <GitCommitIcon size={17} />
                <span>测试与提交</span>
              </button>
            )}
            <small className={a.hint}>
              {ws.loading ? "正在加载…" : "Shift + Enter 换行"}
            </small>
            <button
              className={a.send}
              title="发送"
              aria-label="发送"
              disabled={!text.trim() || ask.isPending || !ready}
              type="submit"
            >
              <ArrowUpIcon size={21} />
            </button>
          </div>
        </form>
      </div>
      {preview && id !== undefined && (
        <AgentPreview
          id={id}
          preview={preview}
          close={() => setPreview(undefined)}
        />
      )}
    </div>
  );
}

export function AgentConsole(props: {
  id?: number;
  page: AgentPage;
  visible: boolean;
  focused: boolean;
}) {
  const account = useAccount();
  return (
    <ScopedConsole
      key={props.id ?? "workbench:" + (account.data?.login ?? "")}
      {...props}
    />
  );
}
