"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  GitCommitIcon,
  SyncIcon,
  ChevronDownIcon,
  BeakerIcon,
  FileDiffIcon,
} from "@primer/octicons-react";
import { sendDesktop } from "@/lib/api/desktop";
import type { Preview } from "./AgentPreview";
import s from "./AgentDelivery.module.css";

interface Plan {
  snapshot: string;
  head: string;
  branch: string;
  remote: string | null;
  ahead: number | null;
  files: { path: string; code: string; suggested: boolean; partial: boolean }[];
  skipped: number;
  selected: string[];
  patch: string;
  added: number;
  removed: number;
  message: string;
  checks: { id: string; directory: string; command: string; script: string }[];
}
interface Outcome {
  summary: string;
  sha?: string;
  pushed?: boolean;
  warning?: string;
  check?: {
    status: string;
    elapsed: number;
    code: number | null;
    output: string;
    truncated: boolean;
  };
}
const labels = {
  check: "运行检查",
  commit: "提交",
  commit_push: "提交并推送",
  push: "推送",
};
type Action = keyof typeof labels;

interface Props {
  id: number;
  chatId: string;
  position: number;
  version: string;
  expanded: boolean;
  preview: (value: Preview) => void;
  onDebug?: (report: string) => void;
}

export function AgentDelivery({
  id,
  chatId,
  position,
  version,
  expanded,
  preview,
  onDebug,
}: Props) {
  const client = useQueryClient();
  const [open, setOpen] = useState(expanded);
  const [selection, setSelection] = useState<string[] | null>(null);
  const [message, setMessage] = useState<string>();
  const [checkId, setCheckId] = useState("");
  const [confirmation, setConfirmation] = useState<{
    action: Action;
    snapshot: string;
  }>();
  const [lastCheck, setLastCheck] = useState<{
    snapshot: string;
    result: Outcome;
  }>();
  const [receipt, setReceipt] = useState<Outcome>();
  const confirmBox = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (confirmation) confirmBox.current?.scrollIntoView({ block: "nearest" });
  }, [confirmation]);
  const endpoint = "/checkouts/" + id + "/agent/delivery";
  const scope = { chat_id: chatId, position, version };
  const review = useQuery({
    queryKey: ["agent-delivery", id, scope, selection],
    queryFn: () =>
      sendDesktop<Plan>(endpoint, {
        ...scope,
        action: "review",
        selected: selection,
      }),
    enabled: open,
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    placeholderData: (prior) => prior,
  });
  const plan = review.data;
  const selected = selection ?? plan?.selected ?? [];
  const check = plan?.checks.find((c) => c.id === checkId) ?? plan?.checks[0];
  const fallback =
    selected.length === 1
      ? "更新 " + selected[0]
      : selected.length
        ? "更新 " + selected[0] + " 等 " + selected.length + " 个文件"
        : "";
  const title = message ?? (plan?.message || fallback.slice(0, 240));
  const run = useMutation({
    mutationFn: ({ action, snapshot }: { action: Action; snapshot: string }) =>
      sendDesktop<Outcome>(endpoint, {
        ...scope,
        action,
        snapshot,
        confirmed: true,
        selected,
        message: title.trim(),
        check_id: check?.id ?? "",
      }),
    retry: false,
    onSuccess: (result, { snapshot }) => {
      if (result.check) setLastCheck({ snapshot, result });
      else {
        setReceipt(result);
        setMessage(undefined);
        setSelection([]);
      }
      setConfirmation(undefined);
      for (const key of [
        ["chat-detail"],
        ["checkout", id],
        ["changes", id],
        ["file-diff", id],
        ["project-map", id],
        ["agent-delivery", id],
      ]) {
        void client.invalidateQueries({ queryKey: key });
      }
      client.setQueryData(["graph-target", id], null);
    },
    onError: () => setConfirmation(undefined),
  });
  const busy = run.isPending || review.isFetching;
  const action =
    confirmation?.snapshot === plan?.snapshot
      ? confirmation?.action
      : undefined;
  const blocked = busy || !!review.error || !!run.error;
  const canCommit = !!plan?.branch && !!selected.length && !!title.trim();
  const receiptCheck = lastCheck?.result.check;
  function refresh() {
    setConfirmation(undefined);
    run.reset();
    if (review.error && selection === null) setSelection([]);
    else if (selection === null) void review.refetch();
    else setSelection(null);
  }
  function request(operation: Action) {
    if (!plan || blocked) return;
    setConfirmation({ action: operation, snapshot: plan.snapshot });
  }
  const pendingCommits =
    plan?.ahead == null
      ? "未找到同名远程分支的本地记录，可能会发布整个分支的历史。"
      : plan.ahead
        ? "将同步此前的 " + plan.ahead + " 个本地提交（按跟踪记录估算）。"
        : "将同步当前分支的所有待推送提交。";
  return (
    <section className={s.card} aria-label="测试与提交">
      <div className={s.bar}>
        <button
          type="button"
          aria-expanded={open}
          aria-label={open ? "收起测试与提交" : "展开测试与提交"}
          className={s.heading}
          onClick={() => {
            setOpen((v) => !v);
            setConfirmation(undefined);
          }}
        >
          <GitCommitIcon size={18} />
          测试与提交
          <ChevronDownIcon />
        </button>
        {open && (
          <>
            <span title={plan?.branch}>
              {plan ? plan.branch || "分离 HEAD" : "检查工作区…"}
            </span>
            <button
              type="button"
              aria-label="刷新工作区状态"
              title="刷新工作区状态"
              disabled={busy}
              onClick={refresh}
            >
              <SyncIcon
                className={review.isFetching ? "is-spinning" : undefined}
              />
            </button>
          </>
        )}
      </div>
      {open && (
        <>
          {review.error && (
            <p role="alert">{review.error.message} 请刷新工作区状态。</p>
          )}
          {plan && (
            <>
              <div className={s.block}>
                <div className={s.label}>
                  <BeakerIcon /> 测试与构建
                </div>
                {check ? (
                  <>
                    <div className={s.line}>
                      <select
                        aria-label="检查命令"
                        value={check.id}
                        disabled={busy || !!action}
                        onChange={(e) => setCheckId(e.target.value)}
                      >
                        {plan.checks.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.id}
                          </option>
                        ))}
                      </select>
                      {!action && (
                        <button
                          type="button"
                          disabled={blocked}
                          onClick={() => request("check")}
                        >
                          运行检查
                        </button>
                      )}
                    </div>
                  </>
                ) : (
                  <small>未识别到支持的测试或构建命令。</small>
                )}
                {action === "check" && check && (
                  <div className={s.confirm}>
                    <strong>{check.id}</strong>
                    {check.script && <code>{check.script}</code>}
                    <span>
                      将在本机执行仓库代码，可能修改文件或访问网络。请仅对可信项目运行。
                    </span>
                    {confirmButtons("确认运行")}
                  </div>
                )}
                {receiptCheck && lastCheck && (
                  <details
                    className={s.log}
                    open={receiptCheck.status !== "通过"}
                  >
                    <summary data-success={receiptCheck.status === "通过"}>
                      {lastCheck.result.summary} · {receiptCheck.elapsed} 秒
                    </summary>
                    <pre>
                      {receiptCheck.truncated ? "…仅保留末尾输出\n" : ""}
                      {receiptCheck.output || "没有输出"}
                    </pre>
                  </details>
                )}
                {receiptCheck &&
                  lastCheck &&
                  receiptCheck.status !== "通过" &&
                  receiptCheck.output && (
                    <div className={s.buttons}>
                      <button
                        type="button"
                        disabled={!onDebug || busy}
                        onClick={() =>
                          onDebug?.(
                            lastCheck.result.summary +
                              "\n" +
                              receiptCheck.output.slice(-3400),
                          )
                        }
                      >
                        将报错填入输入框
                      </button>
                      <small>请检查敏感信息后再发送。</small>
                    </div>
                  )}
                {lastCheck &&
                  !receipt &&
                  lastCheck.snapshot !== plan.snapshot && (
                    <small>上次检查之后，工作区或所选文件已变化。</small>
                  )}
              </div>
              <div className={s.block}>
                <div className={s.line}>
                  <strong>
                    已选 {selected.length} / {plan.files.length} 个文件
                  </strong>
                  {plan.patch && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        preview({
                          kind: "patch",
                          files: selected,
                          patch: plan.patch,
                        })
                      }
                    >
                      <FileDiffIcon /> 查看差异 <b>+{plan.added}</b>{" "}
                      <em>−{plan.removed}</em>
                    </button>
                  )}
                </div>
                {!!plan.files.length && (
                  <>
                    <small>
                      按整份文件提交，包含已有改动。仅自动勾选应用补丁前干净且之后未改动的文件。
                    </small>
                    <div className={s.files}>
                      {plan.files.map((file) => (
                        <label key={file.path} title={file.path}>
                          <input
                            type="checkbox"
                            disabled={
                              busy ||
                              file.partial ||
                              !!action ||
                              (!selected.includes(file.path) &&
                                selected.length >= 80)
                            }
                            checked={selected.includes(file.path)}
                            onChange={(e) =>
                              setSelection(
                                e.target.checked
                                  ? [...selected, file.path]
                                  : selected.filter((p) => p !== file.path),
                              )
                            }
                          />
                          <code>{file.code.trim()}</code>
                          <span>
                            {file.path}
                            {file.partial && " · 已部分暂存，请先整理暂存区"}
                          </span>
                        </label>
                      ))}
                    </div>
                    <input
                      className={s.message}
                      aria-label="提交说明"
                      placeholder="填写提交说明"
                      maxLength={240}
                      value={title}
                      onChange={(e) => setMessage(e.target.value)}
                      disabled={busy || !!action}
                    />
                  </>
                )}
                {!plan.files.length && <small>没有可提交的文本改动。</small>}
                {!!plan.skipped && (
                  <small>
                    已排除 {plan.skipped}{" "}
                    项依赖、构建产物、敏感路径或不支持的文件。
                  </small>
                )}
                {!plan.branch ? (
                  <small>请先切换到本地分支再提交。</small>
                ) : (
                  !plan.remote && (
                    <small>没有匹配的 GitHub origin，可在本地提交。</small>
                  )
                )}
                {!action && (
                  <div className={s.buttons}>
                    {!!plan.files.length && (
                      <button
                        type="button"
                        disabled={blocked || !canCommit}
                        onClick={() => request("commit")}
                      >
                        仅提交
                      </button>
                    )}
                    {plan.remote && !!plan.files.length && (
                      <button
                        type="button"
                        className={s.primary}
                        disabled={blocked || !canCommit}
                        onClick={() => request("commit_push")}
                      >
                        提交并推送
                      </button>
                    )}
                    {plan.remote && plan.head && (
                      <button
                        type="button"
                        disabled={blocked}
                        onClick={() => request("push")}
                      >
                        仅推送已有提交
                      </button>
                    )}
                  </div>
                )}
                {action && action !== "check" && (
                  <div className={s.confirm}>
                    {action === "push" ? (
                      <>
                        <strong>推送当前提交 {plan.head.slice(0, 10)}</strong>
                        <span>不包含工作区中的未提交改动。</span>
                      </>
                    ) : (
                      <>
                        <strong>
                          将 {selected.length} 个文件提交到 {plan.branch}
                        </strong>
                        <span>{title}</span>
                        {receiptCheck?.status === "通过" &&
                          lastCheck?.snapshot !== plan.snapshot && (
                            <span>当前选择与上次通过检查的工作区不同。</span>
                          )}
                        {receiptCheck?.status !== "通过" && (
                          <span>
                            {receiptCheck
                              ? "上次检查未通过。"
                              : "本次尚未运行检查。"}
                          </span>
                        )}
                      </>
                    )}
                    {action !== "commit" && (
                      <>
                        <code>
                          {plan.remote} → {plan.branch}
                        </code>
                        <span>{pendingCommits}</span>
                      </>
                    )}
                    {confirmButtons("确认" + labels[action])}
                  </div>
                )}
              </div>
            </>
          )}
          {run.isPending && (
            <p role="status">
              {run.variables.action === "check"
                ? "正在执行检查，最长 3 分钟…"
                : "正在执行 Git 操作…"}
            </p>
          )}
          {run.error && (
            <p role="alert">{run.error.message} 请刷新工作区状态后重试。</p>
          )}
          {receipt && (
            <p role="status">
              {receipt.summary}
              {receipt.warning && <span role="alert"> {receipt.warning}</span>}
            </p>
          )}
        </>
      )}
    </section>
  );

  function confirmButtons(label: string) {
    return (
      <div className={s.buttons} ref={confirmBox}>
        <button
          type="button"
          disabled={busy}
          onClick={() => setConfirmation(undefined)}
        >
          取消
        </button>
        <button
          type="button"
          className={s.primary}
          disabled={blocked}
          onClick={() => {
            if (confirmation && action) run.mutate(confirmation);
          }}
        >
          {label}
        </button>
      </div>
    );
  }
}
