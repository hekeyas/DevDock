"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertIcon,
  CheckCircleFillIcon,
  CheckIcon,
  CopyIcon,
  FileCodeIcon,
  LinkExternalIcon,
  RocketIcon,
  StopIcon,
  SyncIcon,
} from "@primer/octicons-react";
import { desktop, sendDesktop } from "@/lib/api/desktop";
import { AgentProgress } from "./AgentProgress";
import { AgentTrace, type Trace } from "./AgentTrace";
import { Problem } from "./DockFrame";
import d from "./Dock.module.css";
import s from "./Deployment.module.css";

interface Source {
  path: string;
  line: number;
  text: string;
}
interface Step {
  phase: "install" | "build" | "start" | "manual";
  title: string;
  directory: string;
  argv: string[];
  source: Source | null;
}
interface Target {
  name: string;
  description: string;
  mode: "local" | "manual" | "server";
  requirements: string[];
  variables: string[];
  missing: string[];
  steps: Step[];
  port: string;
  health_path: string;
  verify: string;
  evidence: Source[];
}
interface Plan {
  id: string;
  version: string;
  goal: string;
  summary: string;
  questions: string[];
  files: string[];
  targets: Target[];
  trace?: Trace;
}
interface Inventory {
  version: string;
  count: number;
  candidates: string[];
  plan: Plan | null;
  stale: boolean;
}
interface Review {
  ticket: string | null;
  checks: { label: string; ok: boolean; detail: string }[];
  url: string | null;
  steps: Step[];
}
interface Run {
  id: string;
  state: string;
  name: string;
  step: number;
  steps: string[];
  code: number | null;
  url: string | null;
  message: string;
  log: string;
}

const mode = { local: "本机运行", server: "服务器指引", manual: "手动部署" };
const phase = { install: "安装", build: "构建", start: "启动", manual: "操作" };
const busy = (run?: Run | null) =>
  !!run && !["failed", "stopped"].includes(run.state);
const quote = (value: string) =>
  /^[\w./:=@+-]+$/.test(value)
    ? value
    : "'" + value.replaceAll("'", "'\\''") + "'";
const command = (step: Step) => step.argv.map(quote).join(" ");
function Copy({ text, label }: { text: string; label?: string }) {
  const [state, set] = useState("");
  return (
    <button
      type="button"
      className={label ? d.button : s.copy}
      aria-label={label || "复制命令"}
      title={state || label || "复制命令"}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          set("已复制");
        } catch {
          set("请手动复制");
        }
        window.setTimeout(() => set(""), 1800);
      }}
    >
      {state === "已复制" ? <CheckIcon /> : <CopyIcon />}
      {label ? state || label : state === "请手动复制" ? state : null}
    </button>
  );
}

function SourceLink({ source, id }: { source: Source; id: number }) {
  return (
    <Link
      title={source.text}
      href={
        "/local/" +
        id +
        "/editor?view=source&file=" +
        encodeURIComponent(source.path) +
        "&line=" +
        source.line
      }
    >
      {source.path} · {source.line}
    </Link>
  );
}

function instructions(target: Target, steps: Step[], url?: string | null) {
  return [
    "# " + target.name,
    target.description,
    ...target.requirements.map((x) => "- " + x),
    ...target.variables.map((x) => "- 环境变量 " + x),
    ...target.missing.map((x) => "- 待确认 " + x),
    ...steps.map((x, i) =>
      [String(i + 1) + ". " + x.title + "（" + x.directory + "）", command(x)]
        .filter(Boolean)
        .join("\n"),
    ),
    "验收 " + (url || "") + " " + target.verify,
    ...target.evidence.map((x) => x.path + "#L" + x.line),
  ].join("\n\n");
}

function Runtime({
  run,
  base,
  refresh,
}: {
  run: Run;
  base: string;
  refresh: () => void;
}) {
  const stop = useMutation({
    mutationFn: () => sendDesktop(base + "/" + run.id + "/stop", {}),
    onSuccess: refresh,
    retry: false,
  });
  const active = busy(run);
  const ok = run.state === "running";
  return (
    <section className={s.runtime} aria-label="运行状态">
      <div className={s.row}>
        <div>
          <strong className={s.inline}>
            {ok ? (
              <CheckCircleFillIcon className={s.good} />
            ) : active ? (
              <SyncIcon className="is-spinning" />
            ) : null}
            {run.name}
          </strong>
          <p role="status" className={run.state === "failed" ? s.warn : ""}>
            {run.message}
            {run.code ? " · HTTP " + run.code : ""}
          </p>
        </div>
        <div className={s.inline}>
          {ok && run.url && (
            <a
              className={d.primary}
              href={run.url}
              target="_blank"
              rel="noreferrer"
            >
              打开应用 <LinkExternalIcon />
            </a>
          )}
          {active && (
            <button
              className={d.button}
              disabled={stop.isPending || stop.isSuccess}
              onClick={() => stop.mutate()}
            >
              <StopIcon />
              {stop.isSuccess ? "停止中…" : "停止并清理"}
            </button>
          )}
        </div>
      </div>
      {active && (
        <ol className={s.stages}>
          {[...run.steps, "HTTP 验收"].map((title, i) => {
            const current = ["verify", "running", "unhealthy"].includes(
              run.state,
            )
              ? run.steps.length
              : run.step;
            return (
              <li
                key={i}
                data-state={
                  i < current || ok
                    ? "done"
                    : i === current
                      ? "active"
                      : "pending"
                }
              >
                {i < current || ok ? "✓ " : ""}
                {title}
              </li>
            );
          })}
        </ol>
      )}
      {run.log && (
        <details open={run.state === "failed"}>
          <summary>运行日志</summary>
          <pre className={s.logs}>{run.log}</pre>
        </details>
      )}
      {stop.error && <Problem message={stop.error.message} />}
    </section>
  );
}

function Route({
  id,
  plan,
  index,
  disabled,
  onStart,
}: {
  id: number;
  plan: Plan;
  index: number;
  disabled: boolean;
  onStart: (r: Run) => void;
}) {
  const target = plan.targets[index];
  const local = target.mode === "local";
  const base = "/checkouts/" + id + "/deployment";
  const [port, setPort] = useState(target.port);
  const [accepted, accept] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [done, setDone] = useState<number[]>([]);
  const choice = {
    plan_id: plan.id,
    target: index,
    port: port === target.port ? "" : port,
  };
  const checksRef = useRef<HTMLElement>(null);
  const check = useMutation({
    mutationFn: () => sendDesktop<Review>(base + "/check", choice),
    retry: false,
  });
  useEffect(() => {
    if (check.data) checksRef.current?.scrollIntoView({ block: "nearest" });
  }, [check.data]);
  const start = useMutation({
    mutationFn: () =>
      sendDesktop<Run>(base + "/start", {
        ...choice,
        ticket: check.data?.ticket,
        confirmed: accepted,
        values,
      }),
    onSuccess: (r) => {
      setValues({});
      accept(false);
      check.reset();
      onStart(r);
    },
    onError: () => {
      accept(false);
      check.reset();
    },
    retry: false,
  });
  const steps = check.data?.steps ?? target.steps;
  const reviewTarget =
    check.data?.url && port && target.port && port !== target.port
      ? {
          ...target,
          requirements: target.requirements.map((x) =>
            x.replaceAll(target.port, port),
          ),
          verify: target.verify.replaceAll(target.port, port),
        }
      : target;
  const pending = disabled || start.isPending || check.isPending;
  const ready = !!check.data?.ticket;
  const complete = target.variables.every((k) => !!values[k]);
  return (
    <article className={s.route}>
      <div className={s.row}>
        <h3>{target.name}</h3>
        <Copy
          text={instructions(reviewTarget, steps, check.data?.url)}
          label="复制方案"
        />
      </div>
      <p>{target.description}</p>
      {!!target.requirements.length && (
        <div className={s.pills}>
          {reviewTarget.requirements.map((r, i) => (
            <span key={i}>{r}</span>
          ))}
        </div>
      )}
      {!!target.missing.length && (
        <div className={s.warn}>
          <strong className={s.inline}>
            <AlertIcon />
            待确认
          </strong>
          {target.missing.map((r, i) => (
            <p key={i}>{r}</p>
          ))}
        </div>
      )}
      {!local && !!target.variables.length && (
        <p>需要配置的环境变量　{target.variables.join("、")}</p>
      )}
      <h4>
        {local ? "安装与启动步骤" : "部署清单"}
        {!local && !!steps.length && (
          <small>
            　已核对 {done.length}/{steps.length}
          </small>
        )}
      </h4>
      <ol className={s.steps}>
        {steps.map((step, i) => (
          <li key={i}>
            {local ? (
              <span className={s.num}>{i + 1}</span>
            ) : (
              <input
                aria-label={"核对 " + step.title}
                type="checkbox"
                checked={done.includes(i)}
                onChange={(e) =>
                  setDone(
                    e.target.checked
                      ? [...done, i]
                      : done.filter((n) => n !== i),
                  )
                }
              />
            )}
            <div>
              <div className={s.row}>
                <strong>{step.title}</strong>
                <small>
                  {phase[step.phase]} ·{" "}
                  {step.directory === "." ? "仓库根目录" : step.directory}
                </small>
              </div>
              {!!step.argv.length && (
                <div className={s.command}>
                  <code>{command(step)}</code>
                  <Copy text={command(step)} />
                </div>
              )}
              {step.source ? (
                <SourceLink id={id} source={step.source} />
              ) : (
                <small>缺少可核对的源码行，仅供参考</small>
              )}
            </div>
          </li>
        ))}
      </ol>
      {target.verify && (
        <p>
          <b>验收方式　</b>
          {reviewTarget.verify}
        </p>
      )}
      <details className={s.proof}>
        <summary>查看源码依据 · {target.evidence.length} 处</summary>
        {target.evidence.map((x, i) => (
          <div key={i}>
            <SourceLink source={x} id={id} />
            <code>{x.text}</code>
          </div>
        ))}
      </details>
      {!local ? (
        <p className={s.hint}>
          请在目标环境逐项核对。此清单不会连接服务器或执行命令。
        </p>
      ) : (
        <section ref={checksRef} className={s.confirm}>
          <div className={s.row}>
            <h3>本机环境</h3>
            <div className={s.inline}>
              <label>
                端口{" "}
                <input
                  className={s.port}
                  inputMode="numeric"
                  value={port}
                  maxLength={5}
                  disabled={pending}
                  onChange={(e) => {
                    setPort(e.target.value.replace(/\D/g, ""));
                    check.reset();
                    start.reset();
                    accept(false);
                  }}
                />
              </label>
              <button
                className={ready ? d.button : d.primary}
                disabled={
                  pending ||
                  (port !== target.port &&
                    (Number(port) < 1024 || Number(port) > 65535))
                }
                onClick={() => {
                  accept(false);
                  start.reset();
                  check.mutate();
                }}
              >
                {check.isPending && <SyncIcon className="is-spinning" />}
                {check.data ? "重新检查" : "检查本机环境"}
              </button>
            </div>
          </div>
          {port !== target.port &&
            (Number(port) < 1024 || Number(port) > 65535) && (
              <p>请输入 1024 至 65535 之间的端口。</p>
            )}
          {check.error && <Problem message={check.error.message} />}
          {check.data && (
            <ul className={s.checks}>
              {check.data.checks.map((c, i) => (
                <li key={i}>
                  {c.ok ? (
                    <CheckCircleFillIcon className={s.good} />
                  ) : (
                    <AlertIcon className={s.warnIcon} />
                  )}
                  <span>
                    <b>{c.label}</b>　{c.detail}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {ready && (
            <>
              {!!target.variables.length && (
                <div className={s.variables}>
                  <b>启动配置</b>
                  <p>
                    仅传给本次启动进程，停止后需要重新填写。请使用测试配置。
                  </p>
                  {target.variables.map((v) => (
                    <label key={v}>
                      {v}
                      <input
                        type="password"
                        autoComplete="off"
                        value={values[v] ?? ""}
                        onChange={(e) =>
                          setValues({ ...values, [v]: e.target.value })
                        }
                      />
                    </label>
                  ))}
                </div>
              )}
              <label className={s.trust}>
                <input
                  type="checkbox"
                  disabled={pending}
                  checked={accepted}
                  onChange={(e) => accept(e.target.checked)}
                />
                <span>
                  我信任该仓库并已核对以上命令。程序在本机临时副本中运行，拥有当前用户权限，可联网或写入其他目录。停止会清理副本内的数据。
                </span>
              </label>
              <div className={s.row}>
                <small>启动后将检查 {check.data?.url}</small>
                <button
                  className={d.primary}
                  disabled={!accepted || !complete || pending}
                  onClick={() => start.mutate()}
                >
                  <RocketIcon />
                  确认安装并启动
                </button>
              </div>
            </>
          )}
          {start.error && <Problem message={start.error.message} />}
        </section>
      )}
    </article>
  );
}

export function Deployment({ id, head }: { id: number; head: string | null }) {
  const client = useQueryClient();
  const base = "/checkouts/" + id + "/deployment";
  const key = ["deployment", id, head];
  const runtimeKey = ["deployment-run", id];
  const panel = useRef<HTMLDivElement>(null);
  const reveal = useRef(false);
  const [selected, select] = useState(0);
  const [goal, setGoal] = useState<string>();
  const [runId, setRunId] = useState("");
  const inventory = useQuery({
    queryKey: key,
    queryFn: () => desktop<Inventory>(base),
    retry: false,
    refetchOnMount: "always",
  });
  const run = useQuery({
    queryKey: runtimeKey,
    queryFn: () => desktop<Run | null>(base + "/status"),
    refetchInterval: (q) => (busy(q.state.data) ? 1200 : 5000),
    retry: false,
  });
  useEffect(() => {
    if (run.data?.id && reveal.current) {
      reveal.current = false;
      panel.current?.scrollIntoView({ block: "start" });
    }
  }, [run.data?.id]);
  const data = inventory.data;
  const plan = data?.plan;
  const prompt = goal ?? plan?.goal ?? "";
  const scan = useMutation({
    mutationFn: async () => {
      const tag = crypto.randomUUID();
      setRunId(tag);
      const current = await desktop<Inventory>(base);
      return sendDesktop<Plan>(
        base + "/analyze",
        { version: current.version, goal: prompt },
        "POST",
        tag,
      );
    },
    onSuccess: async () => {
      select(0);
      setGoal(undefined);
      await inventory.refetch();
    },
    onSettled: () => setRunId(""),
    retry: false,
  });
  const active = busy(run.data);
  const index = selected < (plan?.targets.length ?? 0) ? selected : 0;
  const disabled = active || scan.isPending;
  return (
    <div ref={panel} className={s.deploy}>
      {run.data && (
        <Runtime
          run={run.data}
          key={run.data.id}
          base={base}
          refresh={() => void run.refetch()}
        />
      )}
      {run.error && (
        <Problem message={run.error.message} retry={() => void run.refetch()} />
      )}
      <section className={s.start}>
        <div className={s.row}>
          <div className={s.inline}>
            <span className={s.rocket}>
              <RocketIcon size={21} />
            </span>
            <div>
              <h2>{plan ? "部署方案" : "从源码识别部署方式"}</h2>
              <p>
                {plan
                  ? "已读取 " + plan.files.length + " 份文件 · 方案保存在本机"
                  : "由项目模型读取文档、构建配置和源码。识别期间不会执行命令。"}
              </p>
            </div>
          </div>
          <button
            className={d.button}
            disabled={disabled || inventory.isFetching}
            onClick={() => void inventory.refetch()}
          >
            <SyncIcon className={inventory.isFetching ? "is-spinning" : ""} />
            刷新仓库
          </button>
        </div>
        {inventory.error && (
          <Problem
            message={inventory.error.message}
            retry={() => void inventory.refetch()}
          />
        )}
        {data?.stale && (
          <p className={s.warn}>仓库已变化，请重新识别部署方式。</p>
        )}
        {data && !plan && (
          <div className={s.pills}>
            {data.candidates.slice(0, 5).map((p) => (
              <span key={p}>
                <FileCodeIcon size={13} />
                {p}
              </span>
            ))}
            <small>共 {data.count} 个可用文件</small>
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!disabled && data?.count) scan.mutate();
          }}
          className={s.request}
        >
          <input
            value={prompt}
            onChange={(e) => setGoal(e.target.value)}
            disabled={disabled}
            maxLength={600}
            aria-label="补充部署要求"
            placeholder="可选，指定服务或环境，例如只部署官网。请勿填写密钥"
          />
          <button className={d.primary} disabled={disabled || !data?.count}>
            {scan.isPending ? (
              <SyncIcon className="is-spinning" />
            ) : (
              <RocketIcon />
            )}
            {scan.isPending ? "正在识别…" : plan ? "重新识别" : "开始识别"}
          </button>
        </form>
        {data && data.count === 0 && <p>仓库内没有可读取的源码或文档。</p>}
        {runId && <AgentProgress runId={runId} compact />}
        {scan.error && <Problem message={scan.error.message} />}
        {!plan && !scan.isPending && (
          <div className={s.flow}>
            <span>01　识别应用</span>
            <span>02　核对安装步骤</span>
            <span>03　检查环境</span>
            <span>04　启动与验收</span>
          </div>
        )}
        {plan && !scan.isPending && (
          <>
            {run.data ? (
              <details>
                <summary>识别时的判断</summary>
                <p>{plan.summary}</p>
              </details>
            ) : (
              <p className={s.summary}>{plan.summary}</p>
            )}
            {!!plan.questions.length && (
              <div className={s.warn}>
                <b>需要补充的信息</b>
                {plan.questions.map((q, i) => (
                  <p key={i}>{q}</p>
                ))}
              </div>
            )}
            {plan.trace && !active && <AgentTrace trace={plan.trace} />}
          </>
        )}
      </section>
      {plan && !scan.isPending && plan.targets.length > 0 && (
        <div className={s.body}>
          <div className={s.options} aria-label="选择部署方案">
            {plan.targets.map((t, i) => (
              <button
                key={i}
                aria-pressed={i === index}
                onClick={() => select(i)}
              >
                <small>{mode[t.mode]}</small>
                <strong>{t.name}</strong>
              </button>
            ))}
          </div>
          <Route
            key={plan.id + "-" + index}
            id={id}
            plan={plan}
            index={index}
            disabled={disabled || !!run.error || run.isPending}
            onStart={(r) => {
              reveal.current = true;
              client.setQueryData(runtimeKey, r);
              void run.refetch();
            }}
          />
        </div>
      )}
    </div>
  );
}
