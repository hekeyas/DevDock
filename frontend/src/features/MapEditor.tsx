import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PlusIcon, TrashIcon, XIcon } from "@primer/octicons-react";
import { sendDesktop } from "@/lib/api/desktop";
import type { FunctionalReport } from "./FeatureMap";
import s from "./Dock.module.css";
import m from "./MapEditor.module.css";

type Link = {
  source: string;
  target: string;
  label: string;
  description: string;
  original?: number;
  key: string;
};

function editable(report: FunctionalReport) {
  return {
    purpose: { title: report.purpose.title, text: report.purpose.text },
    areas: report.areas.map(({ id, title, text, group }) => ({
      id,
      title,
      text,
      group: group ?? "",
    })),
    connections: report.connections.map<Link>((e, original) => ({
      source: e.source,
      target: e.target,
      label: e.label ?? "",
      description: e.description ?? "",
      original,
      key: String(original),
    })),
    flow: report.flow.map((t) => t.id),
  };
}

export function MapEditor({
  repo,
  area,
  version,
  base,
  revision,
  initialId,
  close,
}: {
  repo: number;
  area: string;
  version: string;
  base: FunctionalReport;
  revision: string;
  initialId?: string;
  close: (saved: boolean) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const client = useQueryClient();
  const replacing = revision !== base.revision;
  const [original] = useState(() => editable(base));
  const [data, setData] = useState(original);
  const [filter, setFilter] = useState("");
  const [selected, select] = useState(initialId || original.areas[0]?.id);
  const [open, setOpen] = useState("");
  const [error, setError] = useState("");
  const { purpose, areas, connections, flow } = data;
  const current = areas.find((a) => a.id === selected);
  const names = new Map(
    areas.map((a, i) => [a.id, a.title.trim() || "未命名功能 " + (i + 1)]),
  );
  const related = connections.filter(
    (e) => e.source === selected || e.target === selected,
  );
  const matches = areas.filter((a) =>
    [a.title, a.text, a.group].some((t) =>
      t.toLowerCase().includes(filter.trim().toLowerCase()),
    ),
  );
  const dirty = JSON.stringify(original) !== JSON.stringify(data);

  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    dialog.current
      ?.querySelector<HTMLElement>('nav [aria-pressed="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [selected]);
  useEffect(() => {
    if (open)
      dialog.current
        ?.querySelector<HTMLElement>("[data-edge-form]")
        ?.closest("section")
        ?.scrollIntoView({ block: "nearest" });
  }, [open, selected]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const save = useMutation({
    mutationFn: () =>
      sendDesktop<FunctionalReport>(
        "/checkouts/" + repo + "/map/agent",
        {
          ...data,
          connections: connections.map(({ key, ...entry }) => entry),
          version,
          area,
          revision,
          draft_revision: replacing ? base.revision : undefined,
        },
        "PUT",
      ),
    onSuccess: async (saved) => {
      const key = ["map-agent-report", repo, version, area];
      await client.cancelQueries({ queryKey: key });
      client.setQueryData(key, saved);
      if (!area)
        void client.invalidateQueries({ queryKey: ["project-map", repo] });
      close(true);
    },
    onError: (e) => setError(e.message),
    retry: false,
  });
  function cancel() {
    if (!save.isPending && (!dirty || window.confirm("放弃尚未保存的修改？")))
      close(false);
  }
  function show(id: string) {
    setOpen("");
    select(id);
  }
  function submit() {
    if (!purpose.title.trim()) {
      show("");
      setError("请填写图谱名称。");
      return;
    }
    const used = new Set<string>();
    for (const a of areas) {
      const title = a.title.trim();
      if (!title || used.has(title)) {
        setFilter("");
        show(a.id);
        setError(title ? "功能名称重复，请换一个名称。" : "请填写功能名称。");
        return;
      }
      used.add(title);
    }
    const empty = connections.find((e) => !e.label.trim());
    if (empty) {
      setFilter("");
      show(empty.source);
      setOpen(empty.key);
      setError("请填写关联动作。");
      return;
    }
    if (
      replacing &&
      !window.confirm(
        "用这份草稿替换已保存的个人图谱？原来的手动修改将被覆盖。",
      )
    )
      return;
    setError("");
    save.mutate();
  }
  function addTask() {
    const id = "user:" + crypto.randomUUID();
    setData({
      ...data,
      areas: [...areas, { id, title: "", group: "", text: "" }],
    });
    setFilter("");
    show(id);
    requestAnimationFrame(() =>
      dialog.current
        ?.querySelector<HTMLInputElement>("[name=task-title]")
        ?.focus(),
    );
  }
  function removeTask() {
    if (!current || areas.length === 1) return;
    if (
      !window.confirm(
        "删除「" +
          names.get(selected) +
          "」？同时移除相关的 " +
          related.length +
          " 条关联和流程中的对应步骤。保存后生效。",
      )
    )
      return;
    const rest = areas.filter((a) => a.id !== selected);
    setData({
      ...data,
      areas: rest,
      connections: connections.filter(
        (e) => e.source !== selected && e.target !== selected,
      ),
      flow: flow.filter((id) => id !== selected),
    });
    setFilter("");
    show(rest[0].id);
  }
  function task(values: Partial<(typeof areas)[number]>) {
    setData({
      ...data,
      areas: areas.map((a) => (a.id === selected ? { ...a, ...values } : a)),
    });
  }
  function addLink() {
    const other = areas.find((a) => a.id !== selected);
    if (!other) return;
    const key = crypto.randomUUID();
    setData({
      ...data,
      connections: [
        { source: selected, target: other.id, label: "", description: "", key },
        ...connections,
      ],
    });
    setOpen(key);
  }
  function update(link: Link, values: Partial<Link>) {
    setData({
      ...data,
      connections: connections.map((e) =>
        e === link ? { ...e, ...values } : e,
      ),
    });
  }
  function options(skip?: string) {
    return areas
      .filter((a) => a.id !== skip)
      .map((a) => (
        <option key={a.id} value={a.id}>
          {names.get(a.id)}
        </option>
      ));
  }
  return createPortal(
    <dialog
      aria-labelledby="map-editor-title"
      className={m.dialog}
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault();
        cancel();
      }}
    >
      <div className={m.shell}>
        <div className={m.heading}>
          <div>
            <strong id="map-editor-title">
              {replacing ? "查看与编辑模型草稿" : "编辑图谱"}
            </strong>
            <small>
              {areas.length} 个功能 · {connections.length} 条关联
            </small>
          </div>
          <button className={m.icon} aria-label="关闭编辑器" onClick={cancel}>
            <XIcon size={18} />
          </button>
        </div>
        <div
          className={m.columns}
          inert={save.isPending}
          onChange={() => setError("")}
        >
          <nav className={m.nav} aria-label="选择编辑内容">
            <button
              className={m.item}
              aria-pressed={!current}
              onClick={() => show("")}
            >
              概览与流程
            </button>
            <div className={m.search}>
              <input
                placeholder="查找功能"
                aria-label="查找功能"
                type="search"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
              <button className={s.button} onClick={addTask}>
                <PlusIcon />
                新增功能
              </button>
            </div>
            <div className={m.list}>
              {matches.map((a) => (
                <button
                  key={a.id}
                  className={m.item}
                  aria-pressed={a.id === selected}
                  onClick={() => show(a.id)}
                >
                  {names.get(a.id)}
                </button>
              ))}
              {!matches.length && <small>没有匹配的功能</small>}
            </div>
          </nav>
          <div className={m.body} key={selected}>
            {!current ? (
              <>
                <label>
                  图谱名称
                  <input
                    maxLength={200}
                    value={purpose.title}
                    onChange={(e) =>
                      setData({
                        ...data,
                        purpose: { ...purpose, title: e.target.value },
                      })
                    }
                  />
                </label>
                <label>
                  项目概述
                  <textarea
                    rows={4}
                    maxLength={4000}
                    value={purpose.text}
                    onChange={(e) =>
                      setData({
                        ...data,
                        purpose: { ...purpose, text: e.target.value },
                      })
                    }
                  />
                </label>
                <div className={m.row}>
                  <strong>主要使用流程</strong>
                  <button
                    className={s.button}
                    onClick={() =>
                      setData({ ...data, flow: [...flow, areas[0].id] })
                    }
                  >
                    <PlusIcon />
                    添加步骤
                  </button>
                </div>
                {flow.map((id, i) => (
                  <div key={i} className={m.step}>
                    <span>{i + 1}</span>
                    <select
                      aria-label={"第" + (i + 1) + "步"}
                      value={id}
                      onChange={(e) =>
                        setData({
                          ...data,
                          flow: flow.map((v, k) =>
                            k === i ? e.target.value : v,
                          ),
                        })
                      }
                    >
                      {options()}
                    </select>
                    <button
                      className={m.icon}
                      aria-label={"移除第" + (i + 1) + "步"}
                      onClick={() =>
                        setData({
                          ...data,
                          flow: flow.filter((_, k) => k !== i),
                        })
                      }
                    >
                      <XIcon />
                    </button>
                  </div>
                ))}
              </>
            ) : (
              <>
                <div className={m.fields}>
                  <label>
                    功能名称
                    <input
                      name="task-title"
                      maxLength={200}
                      value={current.title}
                      placeholder="填写功能名称"
                      onChange={(e) => task({ title: e.target.value })}
                    />
                  </label>
                  <label>
                    所属主题
                    <input
                      list="map-topics"
                      maxLength={200}
                      placeholder="可选"
                      value={current.group}
                      onChange={(e) => task({ group: e.target.value })}
                    />
                  </label>
                  <datalist id="map-topics">
                    {[
                      ...new Set(areas.map((a) => a.group).filter(Boolean)),
                    ].map((g) => (
                      <option key={g} value={g} />
                    ))}
                  </datalist>
                </div>
                <label>
                  功能说明
                  <textarea
                    rows={3}
                    maxLength={4000}
                    value={current.text}
                    placeholder="用户能用它做什么？"
                    onChange={(e) => task({ text: e.target.value })}
                  />
                </label>
                <div className={m.row}>
                  <strong>功能关联 · {related.length}</strong>
                  <button
                    className={s.button}
                    onClick={addLink}
                    disabled={areas.length < 2}
                  >
                    <PlusIcon />
                    新增关联
                  </button>
                </div>
                {!related.length && (
                  <small>
                    {areas.length < 2
                      ? "再添加一个功能即可建立关联。"
                      : "暂时没有关联。可以补充它会影响哪些功能。"}
                  </small>
                )}
                {related.map((e) => {
                  const out = e.source === selected;
                  const other = out ? e.target : e.source;
                  return (
                    <section key={e.key} className={m.edge}>
                      <button
                        className={m.summary}
                        aria-expanded={open === e.key}
                        onClick={() => setOpen(open === e.key ? "" : e.key)}
                      >
                        <span>{out ? "→" : "←"}</span>
                        <b>{names.get(other)}</b>
                        <span>{e.label || "填写关联动作"}</span>
                      </button>
                      {open === e.key && (
                        <div className={m.form} data-edge-form>
                          <div className={m.step}>
                            <label>
                              方向
                              <select
                                aria-label="方向"
                                value={out ? "out" : "in"}
                                onChange={() =>
                                  update(e, {
                                    source: e.target,
                                    target: e.source,
                                  })
                                }
                              >
                                <option value="out">影响 →</option>
                                <option value="in">受影响 ←</option>
                              </select>
                            </label>
                            <label>
                              关联功能
                              <select
                                value={other}
                                onChange={(v) =>
                                  update(
                                    e,
                                    out
                                      ? { target: v.target.value }
                                      : { source: v.target.value },
                                  )
                                }
                              >
                                {options(selected)}
                              </select>
                            </label>
                          </div>
                          <label>
                            关联动作
                            <input
                              maxLength={200}
                              value={e.label}
                              placeholder="例如，提交订单"
                              onChange={(v) =>
                                update(e, { label: v.target.value })
                              }
                            />
                          </label>
                          <label>
                            具体影响
                            <textarea
                              rows={2}
                              maxLength={4000}
                              value={e.description}
                              placeholder="这个动作对另一个功能有什么影响？"
                              onChange={(v) =>
                                update(e, { description: v.target.value })
                              }
                            />
                          </label>
                          <button
                            className={m.danger}
                            onClick={() => {
                              if (
                                e.original !== undefined &&
                                !window.confirm("移除这条关联？保存后生效。")
                              )
                                return;
                              setData({
                                ...data,
                                connections: connections.filter((l) => l !== e),
                              });
                              setOpen("");
                            }}
                          >
                            删除关联
                          </button>
                        </div>
                      )}
                    </section>
                  );
                })}
                <div>
                  <button
                    className={m.danger}
                    disabled={areas.length <= 1}
                    onClick={removeTask}
                  >
                    <TrashIcon />
                    删除功能
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
        <div className={m.foot}>
          {error ? (
            <span role="alert">{error}</span>
          ) : (
            <small>
              {replacing
                ? "保存会替换我的图谱，取消可保留原版。"
                : dirty
                  ? "有未保存的修改"
                  : "修改仅保存在本机，不改动项目源码。"}
            </small>
          )}
          <button
            className={s.button}
            disabled={save.isPending}
            onClick={cancel}
          >
            取消
          </button>
          <button
            className={s.primary}
            disabled={save.isPending || (base.manual && !dirty)}
            onClick={submit}
          >
            {save.isPending
              ? "保存中…"
              : replacing
                ? "替换我的图谱"
                : "保存图谱"}
          </button>
        </div>
      </div>
    </dialog>,
    document.body,
  );
}
