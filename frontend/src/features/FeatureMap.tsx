import { useState, useRef } from "react";
import s from "./FeatureMap.module.css";

type Ref = { path: string; line: number };
type Task = Partial<Ref> & {
  id: string;
  title: string;
  text: string;
  role?: string;
  group?: string;
  members?: Ref[];
  actions?: Array<Ref & { label: string; endpoint?: string }>;
};
type Connection = {
  source: string;
  target: string;
  label?: string;
  description?: string;
  evidence: Ref[];
};
export type Features = {
  summary?: {
    title: string;
    text: string;
    files: number;
    routes: number;
    mixed: boolean;
  };
  home: string | null;
  items: Task[];
  groups: { title: string; items: string[]; heading?: string }[];
  links: Connection[];
};
export type FunctionalReport = {
  revision: string;
  manual?: boolean;
  stale?: boolean;
  purpose: Partial<Ref> & { title: string; text: string };
  areas: Task[];
  connections: Connection[];
  flow: Array<Partial<Ref> & { id: string; title: string; text: string }>;
};

// Group only for presentation. Even two effects with identical endpoints
// keep their own descriptions, navigation and evidence.
function byTopic<T>(rows: T[], topic: (row: T) => string | undefined) {
  const buckets = new Map<string, T[]>();
  rows.forEach((row, index) => {
    const key = topic(row);
    const id = key ? "topic:" + key : "row:" + index;
    if (!buckets.has(id)) buckets.set(id, []);
    buckets.get(id)!.push(row);
  });
  return [...buckets.values()];
}

export function FeatureMap({
  features,
  report,
  open,
  edit,
  onTask,
}: {
  features?: Features;
  report?: FunctionalReport | null;
  open: (path: string, line: number) => void;
  edit?: (id: string) => void;
  onTask?: (id: string, title: string, path?: string) => void;
}) {
  const [flat, setFlat] = useState(false);
  const navigation = useRef<HTMLDivElement>(null);
  const [compact, setCompact] = useState(false);
  const [selected, setSelected] = useState("");
  const [trail, setTrail] = useState<string[]>([]);
  const detail = useRef<HTMLElement>(null);
  const [filter, setFilter] = useState("");
  const ai = !!report;
  const tasks = ai ? (report.areas ?? []) : (features?.items ?? []);
  const links = ai ? report.connections : (features?.links ?? []);
  const counts = new Map<string, number>();
  for (const { source, target } of links) {
    counts.set(source, (counts.get(source) ?? 0) + 1);
    if (target !== source) counts.set(target, (counts.get(target) ?? 0) + 1);
  }
  const lookup = new Map(tasks.map((t) => [t.id, t]));
  const home = features?.items.find((t) => t.id === features.home);
  const groups = ai
    ? [{ title: "核心功能", items: tasks.map((t) => t.id) }]
    : (features?.groups ?? []);
  const headings = new Map(
    features?.groups
      .filter((g) => g.heading && g.items.length > 1)
      .map((g) => [g.items[0], g.heading]),
  );
  const ids = groups.flatMap((g) => g.items);
  const order = ids.map((id) => lookup.get(id)!).filter(Boolean);
  const query = filter.trim().toLowerCase();
  const matchesAction = (a: { label: string; endpoint?: string }) =>
    [a.label, a.endpoint].some((v) => v?.toLowerCase().includes(query));
  const hasTopics =
    ai && byTopic(tasks, (t) => t.group).some((rows) => rows.length > 1);
  const grouped = hasTopics && !flat && !query;
  const matches = order.filter(
    (t) =>
      [t.title, t.text, t.group].some((v) =>
        v?.toLowerCase().includes(query),
      ) || t.actions?.some(matchesAction),
  );
  const current = matches.find((t) => t.id === selected) ?? matches[0];
  const matchingActions =
    query && current?.role ? current.actions?.filter(matchesAction) : undefined;
  const actions = matchingActions?.length ? matchingActions : current?.actions;
  const outgoing = links.filter(
    (e) => e.source === current?.id && lookup.has(e.target),
  );
  const incoming = links.filter(
    (e) =>
      e.target === current?.id &&
      lookup.has(e.source) &&
      (ai || !outgoing.some((o) => o.target === e.source)),
  );
  function choose(id: string, via: "list" | "link" | "back" = "list") {
    if (via === "link" && current)
      setTrail((t) => [...t.slice(-19), current.id]);
    else if (via === "back") setTrail((t) => t.slice(0, -1));
    else setTrail([]);
    if (via !== "list" || !id) setFilter("");
    if (id)
      requestAnimationFrame(() => {
        const list = navigation.current;
        const active = list?.querySelector<HTMLElement>(
          'button[aria-pressed="true"]',
        );
        if (active && list) {
          const section = active.closest("details");
          if (section) section.open = true;
          const offset =
            active.getBoundingClientRect().top -
            list.getBoundingClientRect().top;
          if (offset < 0 || offset + active.offsetHeight > list.clientHeight)
            list.scrollTop += offset - list.clientHeight / 2;
        }
        const el = detail.current;
        if (
          el &&
          (el.getBoundingClientRect().top < 60 ||
            el.getBoundingClientRect().top > window.innerHeight * 0.65)
        )
          el.scrollIntoView({ block: "start" });
      });
    setSelected(id);
  }
  function evidence(ref: Partial<Ref>, i: number) {
    const { path, line } = ref;
    if (!path || !line) return null;
    return (
      <button key={i} onClick={() => open(path, line)}>
        {path}:{line}
      </button>
    );
  }
  function taskButton(t: Task) {
    return (
      <section key={t.id}>
        {headings.get(t.id) && !filter && <small>{headings.get(t.id)}</small>}
        <button
          aria-pressed={t.id === current?.id}
          onClick={() => choose(t.id)}
        >
          {t.title}
          {ai && (
            <span className={s.count} aria-label="相关关系数">
              {counts.get(t.id) ?? 0}
            </span>
          )}
        </button>
      </section>
    );
  }
  function relations(edges: Connection[], incoming: boolean) {
    const peer = (e: Connection) => lookup.get(incoming ? e.source : e.target)!;
    const row = (e: Connection, index: number) => {
      const other = peer(e);
      const bothWays =
        !ai &&
        !incoming &&
        links.some((l) => l.source === other.id && l.target === current.id);
      return (
        <button
          className={s.next}
          key={index}
          onClick={() => choose(other.id, "link")}
        >
          <span aria-hidden>{incoming ? "←" : bothWays ? "↔" : "→"}</span>
          <div>
            <b>{other.title}</b>
            {e.label && <small>{e.label}</small>}
            {e.description ? (
              <p>{e.description}</p>
            ) : (
              !incoming &&
              other.text &&
              !other.text.startsWith("可从这里") && <p>{other.text}</p>
            )}
          </div>
        </button>
      );
    };
    return byTopic(edges, (e) => (grouped ? peer(e).group : undefined)).map(
      (items, i) =>
        items.length === 1 ? (
          row(items[0], i)
        ) : (
          <details key={i} className={s.relatedTopic} open={items.length <= 3}>
            <summary>
              {peer(items[0]).group}
              <span>{items.length} 条关联</span>
            </summary>
            {items.map(row)}
          </details>
        ),
    );
  }
  const summary = !ai && features?.summary;
  const purpose = ai ? report.purpose : (home ?? features?.summary);
  const preview = groups
    .filter((g) => !g.items.includes(home?.id ?? ""))
    .slice(0, 5)
    .map((g) => g.title);
  return (
    <div className={s.wrap}>
      <div className={s.intro}>
        <div>
          <small>
            {ai
              ? report.manual
                ? "我的图谱"
                : "模型草稿"
              : summary
                ? [
                    summary.mixed ? "界面与服务" : "源码与注释",
                    summary.files + " 个源码文件",
                    summary.routes ? summary.routes + " 条接口映射" : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")
                : "从界面文字提取的静态线索，可能包含提示信息"}
          </small>
          <h2>{purpose?.title || "功能概览"}</h2>
          {purpose?.text ? (
            <p>{purpose.text}</p>
          ) : (
            preview.length > 0 && <p>可查看{preview.join("、")}等功能。</p>
          )}
        </div>
      </div>
      {ai && report.flow.length > 0 && (
        <section className={s.journey}>
          <h3>
            主要使用流程
            <button
              className={s.collapse}
              aria-expanded={!compact}
              onClick={() => setCompact(!compact)}
            >
              {compact ? "展开步骤" : "收起步骤"}
            </button>
          </h3>
          {!compact && (
            <ol>
              {report.flow.map((step, i) => (
                <li key={i}>
                  <button
                    className={s.step}
                    onClick={() => {
                      setFilter("");
                      choose(step.id);
                    }}
                  >
                    {step.title}
                  </button>
                  <p>{step.text}</p>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}
      {!tasks.length ? (
        ai ? null : (
          <p className={s.empty}>
            未识别出可展示的功能入口。可查看「技术依赖」，或使用上方的「生成草稿」，让项目
            Agent 从实际实现中归纳使用场景。
          </p>
        )
      ) : (
        <div className={s.grid}>
          <nav aria-label={ai ? "项目功能" : "源码线索"}>
            <input
              aria-label="搜索功能或操作"
              placeholder={
                summary && summary.routes
                  ? "搜索功能、操作或接口路径"
                  : "搜索功能或操作"
              }
              value={filter}
              onChange={(e) => {
                setTrail([]);
                setFilter(e.target.value);
              }}
            />
            {hasTopics && (
              <div
                className={s.switcher}
                role="group"
                aria-label="功能展示方式"
              >
                <button aria-pressed={!flat} onClick={() => setFlat(false)}>
                  按主题
                </button>
                <button aria-pressed={flat} onClick={() => setFlat(true)}>
                  全部操作
                </button>
              </div>
            )}
            <div
              className={s.taskList}
              ref={navigation}
              key={query || (flat ? "flat" : "group")}
            >
              {byTopic(matches, (t) => (grouped ? t.group : undefined)).map(
                (rows) =>
                  rows.length === 1 ? (
                    taskButton(rows[0])
                  ) : (
                    <details
                      key={rows[0].group}
                      className={s.topic}
                      open={rows.some((t) => t.id === current?.id) || undefined}
                    >
                      <summary>
                        {rows[0].group}
                        <span>{rows.length} 项</span>
                      </summary>
                      {rows.map(taskButton)}
                    </details>
                  ),
              )}
            </div>
          </nav>
          {current ? (
            <article ref={detail} key={current.id}>
              {trail.length > 0 && lookup.has(trail[trail.length - 1]) && (
                <button
                  className={s.previous}
                  onClick={() => choose(trail[trail.length - 1], "back")}
                >
                  ← 返回{lookup.get(trail[trail.length - 1])?.title}
                </button>
              )}
              <div className={s.caption}>
                <small>{ai ? "功能说明" : (current.role ?? "当前功能")}</small>
                {onTask && (ai || current.path) && (
                  <button
                    onClick={() =>
                      onTask(current.id, current.title, current.path)
                    }
                  >
                    交给项目 Agent
                  </button>
                )}
                {edit && (
                  <button onClick={() => edit(current.id)}>编辑此功能</button>
                )}
              </div>
              <h2>{current.title}</h2>
              {current.text && <p>{current.text}</p>}
              {current.role === "模块线索" && (
                <p className={s.note}>
                  根据源码文件与引用整理。使用「生成草稿」可按用户任务归纳这些模块。
                </p>
              )}
              {current.role && actions?.length ? (
                <details
                  key={query}
                  className={s.actions}
                  open={!!matchingActions?.length || undefined}
                >
                  <summary>
                    {matchingActions?.length
                      ? "匹配的操作"
                      : current.role === "API 接口"
                        ? "接口与源码"
                        : current.role === "模块线索"
                          ? "注释与源码"
                          : "公开操作与源码"}{" "}
                    · {actions.length}
                  </summary>
                  <div className={s.endpoints}>
                    {actions.map((a, i) => (
                      <button
                        key={i}
                        onClick={() => open(a.path, a.line)}
                        title={a.path + ":" + a.line}
                      >
                        <span>
                          {a.label}
                          {a.endpoint && <code>{a.endpoint}</code>}
                        </span>
                        <small>第 {a.line} 行 ↗</small>
                      </button>
                    ))}
                  </div>
                </details>
              ) : (
                !!current.actions?.length && (
                  <details className={s.actions}>
                    <summary>查看界面操作 · {current.actions.length}</summary>
                    <p>{current.actions.map((a) => a.label).join("、")}</p>
                  </details>
                )
              )}
              {outgoing.length > 0 && (
                <>
                  <h3>
                    {ai
                      ? "如何与其他功能配合"
                      : current.role
                        ? "关联模块与服务"
                        : summary
                          ? "关联功能与服务"
                          : "从这里可以前往"}
                  </h3>
                  {relations(outgoing, false)}
                </>
              )}
              {incoming.length > 0 && (
                <>
                  <h3>
                    {ai
                      ? "哪些功能会用到它"
                      : current.role
                        ? "被哪些模块使用"
                        : "也可以从这些功能进入"}
                  </h3>
                  {relations(incoming, true)}
                </>
              )}
              {!incoming.length && !outgoing.length && (
                <p className={s.note}>暂未确认与其他功能的直接联系。</p>
              )}
              {current.path && (
                <details className={s.refs}>
                  <summary>
                    {report?.manual ? "查看原始源码参考" : "查看源码依据"}
                  </summary>
                  {evidence(current, 0)}
                  {current.members?.length ? (
                    <details>
                      <summary>其他实现依据</summary>
                      {current.members
                        .filter(
                          (m) =>
                            m.path !== current.path || m.line !== current.line,
                        )
                        .map(evidence)}
                    </details>
                  ) : null}
                  {!current.role &&
                    current.actions?.map((a, i) => (
                      <div key={i}>
                        {a.label} {evidence(a, i)}
                      </div>
                    ))}
                  {[...outgoing, ...incoming]
                    .filter((e) => e.evidence.length)
                    .map((e, i) => (
                      <div key={i}>
                        {lookup.get(e.source)?.title} →{" "}
                        {lookup.get(e.target)?.title}
                        {ai && e.label && " · " + e.label}
                        {e.evidence.map(evidence)}
                      </div>
                    ))}
                </details>
              )}
            </article>
          ) : (
            <p className={s.empty}>未找到匹配的功能。</p>
          )}
        </div>
      )}
    </div>
  );
}
