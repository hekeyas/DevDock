"use client";

import type { GraphTarget } from "./ProjectMap";
import { usePathname } from "next/navigation";
import { AgentProgress } from "./AgentProgress";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { useWorkbench, type AgentPage } from "@/components/WorkbenchContext";
import type { RepositoryDraft } from "./RepositoryAgent";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { HubotIcon, SyncIcon } from "@primer/octicons-react";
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
import g from "./GitWorkspace.module.css";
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
  origin?: { chat: string; position: number };
  remember?: string;
  candidate?: string;
  accepted?: boolean;
  context?: {
    page: string;
    recent: number;
    graph?: { label: string; path: string; line: number };
    summary: string;
    branch?: string;
    commit?: string;
    calls?: { tool: string; ok: boolean }[];
    delegation?: {
      repo: string;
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
  const { openProject } = useWorkbench();
  const [dialog, setDialog] = useState<"root" | GitHubRepo | null>(null);
  const remote = op.kind === "clone";
  const run = useMutation({
    mutationFn: async () => {
      await sendDesktop("/agents/check-tool", { page, version, tool: op.kind });
      if (location.pathname !== page)
        throw new Error("页面已经切换，请使用当前页面的操作。");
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
  id,
  result,
  version,
  chatId,
  position,
}: {
  id: number;
  result: Reply;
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
  const file = result.changed?.[0] ?? "";
  return (
    <>
      {result.proposal && (
        <div className={a.proposal}>
          <details open>
            <summary>修改预览 · {result.changed?.length} 个文件</summary>
            <div className={g.patch}>
              <pre>
                {result.patch?.split("\n").map((line, i) => (
                  <code
                    key={i}
                    className={
                      line.startsWith("+")
                        ? g.added
                        : line.startsWith("-")
                          ? g.removed
                          : undefined
                    }
                  >
                    {line || " "}
                  </code>
                ))}
              </pre>
            </div>
          </details>
          {result.applied || write.isSuccess ? (
            <div className={a.operation}>
              <span role="status">已应用到工作区</span>
              <Link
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
  result,
  id,
  chat,
  position,
}: {
  result: Reply;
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
  return (
    <>
      {c && (
        <details className={a.readFiles}>
          <summary>本次上下文</summary>
          <p>
            {c.page} · 最近 {c.recent} 轮对话{c.branch ? " · " + c.branch : ""}{" "}
            {c.commit?.slice(0, 8)}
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
          {c.files?.map((v) => (
            <code key={v}>{v}</code>
          ))}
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
  id,
  page: ws,
  visible,
}: {
  id?: number;
  page: AgentPage;
  visible: boolean;
}) {
  const client = useQueryClient(),
    account = useAccount();
  const onMap = usePathname() === "/local/" + id + "/map";
  const target = useQuery<GraphTarget | null>({
    queryKey: ["graph-target", id],
    queryFn: () => null,
    enabled: false,
  }).data;
  const inputId = useId();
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
  useEffect(() => {
    if (id !== undefined && visible && location.pathname.endsWith("/agent")) {
      const target = new URLSearchParams(location.search).get("chat");
      if (target && /^[0-9a-f]{32}$/.test(target)) setSelected(target);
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
  const [text, setText] = useState("");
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
        setSelected(current.id);
      }
      const result = await sendDesktop<Reply>(
        id === undefined ? "/agents/workbench" : "/checkouts/" + id + "/agent",
        {
          chat_id: current.id,
          revision: current.revision,
          message: args.message,
          page: args.page,
          version: args.version,
          active_file: args.activeFile,
          graph_node: args.graph?.node,
          graph_version: args.graph?.version,
          origin_chat: args.handoff?.origin,
          origin_position: args.handoff?.position,
          source_page: args.handoff?.source_page ?? args.sourcePage,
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
        setText((current) => (current.trim() === message ? "" : current));
    },
    onError: (error) => {
      if (error.message.includes("会话已有新消息")) void detail.refetch();
      if (error.message.includes("技能已更新")) ws.reload();
    },
  });
  const skillVersion = ws.skill?.version;
  const { mutate, isPending } = ask;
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
  useEffect(() => {
    if (visible && thread.current)
      thread.current.scrollTop = thread.current.scrollHeight;
  }, [turns.length, ask.isPending, visible]);
  return (
    <div className={a.embedded}>
      <div className={a.chatTools}>
        <Menu
          className={a.chatMenu}
          label="会话"
          value={chatId}
          options={[
            ...(!chatId ? [{ value: "", label: "新对话" }] : []),
            ...(list.data ?? []).map((c) => ({ value: c.id, label: c.title })),
          ]}
          disabled={ask.isPending || !list.data?.length}
          onChange={(v) => {
            setSelected(v);
            setText("");
            ask.reset();
          }}
        />
        <button
          className={s.button}
          disabled={ask.isPending || !chatId}
          onClick={() => {
            setSelected("");
            setNewFlags({ read: true, suggest: true });
            setText("");
            ask.reset();
          }}
        >
          新对话
        </button>
        {id !== undefined && (
          <details>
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
              <Link href={"/settings?tab=projects&repo=" + id}>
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
        {turns.map((turn, i) => (
          <article key={i} className={turn.role === "user" ? a.user : a.answer}>
            {turn.role === "user" ? (
              <p>{turn.text}</p>
            ) : (
              <>
                <div className={a.agentLabel}>
                  <HubotIcon size={16} />
                  {scope}
                </div>
                <MarkdownPreview source={turn.text} />
                {turn.result && (
                  <ContextDetails
                    result={turn.result}
                    id={id}
                    chat={chatId}
                    position={Math.floor(i / 2) + 1}
                  />
                )}
                {Boolean(turn.result?.facts?.length) && (
                  <ul className={a.facts}>
                    {turn.result!.facts!.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                )}
                {turn.result?.reports?.map((report, i) => (
                  <p key={i}>{report}</p>
                ))}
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
                    chatId={chatId}
                    position={Math.floor(i / 2) + 1}
                    id={id}
                    result={turn.result}
                    version={turn.version ?? ""}
                  />
                )}
              </>
            )}
          </article>
        ))}

        {ask.isPending && <AgentProgress runId={runId} />}
        {ask.error && (
          <Problem
            message={ask.error.message}
            retry={
              ready && ask.variables?.page === ws.path && skillVersion
                ? () => ask.mutate({ ...ask.variables!, version: skillVersion })
                : undefined
            }
          />
        )}
      </div>
      {ws.error && <Problem message={ws.error} retry={ws.reload} />}
      <form
        className={a.composer}
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim() && !ask.isPending && ready && ws.skill)
            ask.mutate({
              message: text.trim(),
              page: ws.path,
              version: ws.skill.version,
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
            });
        }}
      >
        {onMap && target && (
          <small>
            当前节点 · {target.label}{" "}
            <button
              type="button"
              onClick={() => client.setQueryData(["graph-target", id], null)}
            >
              移除
            </button>
          </small>
        )}
        <label htmlFor={inputId}>
          {id === undefined
            ? "让 Agent 操作 DevDock"
            : "让 Agent 阅读或修改这个项目"}
        </label>
        <textarea
          id={inputId}
          value={text}
          maxLength={4000}
          rows={3}
          disabled={ask.isPending}
          onChange={(e) => setText(e.target.value)}
          placeholder={
            id === undefined
              ? "例如，查看本地仓库，或把某个仓库切换到 dev 分支"
              : "例如，解释项目的入口，或给 README 添加启动说明"
          }
        />
        <button
          className={s.primary}
          disabled={!text.trim() || ask.isPending || !ready}
          type="submit"
        >
          {ws.loading ? "加载页面技能…" : ask.isPending ? "处理中…" : "发送"}
        </button>
      </form>
    </div>
  );
}

export function AgentConsole(props: {
  id?: number;
  page: AgentPage;
  visible: boolean;
}) {
  const account = useAccount();
  return (
    <ScopedConsole
      key={props.id ?? "workbench:" + (account.data?.login ?? "")}
      {...props}
    />
  );
}
