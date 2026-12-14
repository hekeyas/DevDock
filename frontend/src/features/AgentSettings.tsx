"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { desktop, sendDesktop, useLibrary } from "@/lib/api/desktop";
import { LoadingState } from "@/components/LoadingState";
import { Problem } from "./DockFrame";
import { RepositoryFilterMenu as Menu } from "./RepositoryFilterMenu";
import d from "./Dock.module.css";
import s from "./Settings.module.css";

interface Model {
  id: string;
  provider: string;
  model: string;
  base_url: string;
  has_api_key: boolean;
}
export interface Catalog {
  revision: string;
  default: string;
  providers: { id: string; label: string }[];
  models: Model[];
}
interface Memory {
  id: string;
  text: string;
  source: string;
  updated: string;
}
export interface Preferences {
  profile: string;
  instructions: string;
  memories: Memory[];
  use_memories: boolean;
  suggest_memories: boolean;
  revision: number;
}
const endpoint = "/settings/agents";
const catalogKey = ["model-catalog"];
function choices(c: Catalog) {
  return [
    { value: "codex", label: "本机 Codex CLI" },
    ...c.models.map((m) => ({
      value: m.id,
      label:
        m.model +
        " · " +
        (c.providers.find((p) => p.id === m.provider)?.label ?? m.provider) +
        (m.base_url ? " · " + m.base_url : ""),
    })),
  ];
}

function Models({ catalog }: { catalog: Catalog }) {
  const client = useQueryClient();
  const [provider, setProvider] = useState("openai"),
    [url, setUrl] = useState(""),
    [key, setKey] = useState(""),
    [model, setModel] = useState(""),
    [manual, setManual] = useState(false);
  const custom = provider === "openai-compatible";
  const source = catalog.models.find(
    (m) =>
      m.provider === provider &&
      m.has_api_key &&
      (!custom || m.base_url === url.trim().replace(/\/+$/, "")),
  );
  const fields = {
    provider,
    base_url: custom ? url.trim() : "",
    api_key: key.trim() || null,
    source: source?.id ?? "",
    revision: catalog.revision,
  };
  const discover = useMutation({
    mutationFn: () =>
      sendDesktop<{ models: string[] }>(endpoint + "/discover", fields),
    onSuccess: (r) => {
      setModel(r.models[0] ?? "");
      setManual(!r.models.length);
    },
  });
  const save = useMutation({
    mutationFn: () =>
      sendDesktop<Catalog>(endpoint + "/models", { ...fields, model }),
    onSuccess: (c) => {
      client.setQueryData(catalogKey, c);
      setKey("");
    },
  });
  const select = useMutation({
    mutationFn: (profile: string) =>
      sendDesktop<Catalog>(
        endpoint + "/default",
        { profile, revision: catalog.revision },
        "PUT",
      ),
    onSuccess: (c) => client.setQueryData(catalogKey, c),
  });
  const busy = discover.isPending || save.isPending || select.isPending;
  function reset() {
    discover.reset();
    save.reset();
    setModel("");
    setManual(false);
  }
  return (
    <div className={s.agentForm}>
      <section className={s.section}>
        <h2>默认模型</h2>
        <div className={s.fields}>
          <Menu
            label="默认模型"
            value={catalog.default}
            options={choices(catalog)}
            onChange={(v) => select.mutate(v)}
            disabled={busy}
            className={s.menu}
          />
          <small className={s.note}>
            工作台使用内置角色与当前页面工具。项目可单独选择模型。
          </small>
          {select.error && <Problem message={select.error.message} />}
        </div>
      </section>
      <section className={s.section}>
        <h2>连接模型供应商</h2>
        <fieldset disabled={busy} className={s.fields}>
          <div className={s.field}>
            <span>供应商</span>
            <Menu
              label="供应商"
              value={provider}
              options={catalog.providers.map((p) => ({
                value: p.id,
                label: p.label,
              }))}
              className={s.menu}
              disabled={busy}
              onChange={(v) => {
                reset();
                setProvider(v);
                setUrl("");
                setKey("");
              }}
            />
          </div>
          {custom && (
            <label className={s.field}>
              服务地址
              <input
                type="url"
                value={url}
                placeholder="https://api.example.com/v1"
                onChange={(e) => {
                  reset();
                  setKey("");
                  setUrl(e.target.value);
                }}
              />
            </label>
          )}
          <label className={s.field}>
            API Key
            <input
              type="password"
              autoComplete="new-password"
              value={key}
              maxLength={4096}
              onChange={(e) => {
                reset();
                setKey(e.target.value);
              }}
              placeholder={
                source
                  ? "已保存，留空沿用"
                  : custom
                    ? "免密服务可留空"
                    : "输入供应商的 API Key"
              }
            />
          </label>
          <div className={s.formActions}>
            <button
              type="button"
              className={d.button}
              disabled={busy || (custom ? !url.trim() : !key.trim() && !source)}
              onClick={() => {
                reset();
                discover.mutate();
              }}
            >
              {discover.isPending ? "正在获取模型…" : "测试连接并获取模型"}
            </button>
            {discover.isSuccess && (
              <span className={s.feedback} role="status">
                连接成功 · {discover.data.models.length} 个模型
              </span>
            )}
          </div>
          {discover.error && <Problem message={discover.error.message} />}
          {(discover.data || discover.error) && (
            <>
              <div className={s.field}>
                <span>选择模型</span>
                {manual ? (
                  <input
                    aria-label="模型 ID"
                    value={model}
                    onChange={(e) => {
                      save.reset();
                      setModel(e.target.value);
                    }}
                    placeholder="供应商提供的模型 ID"
                  />
                ) : discover.data?.models.length ? (
                  <Menu
                    label="模型"
                    className={s.menu}
                    value={model}
                    options={discover.data.models.map((v) => ({
                      value: v,
                      label: v,
                    }))}
                    onChange={(v) => {
                      save.reset();
                      setModel(v);
                    }}
                    disabled={busy}
                  />
                ) : null}
                {!manual && (
                  <button
                    className={s.textButton}
                    onClick={() => {
                      setManual(true);
                      setModel("");
                      save.reset();
                    }}
                  >
                    手动输入模型 ID
                  </button>
                )}
              </div>
              <div className={s.formActions}>
                <button
                  className={d.primary}
                  disabled={busy || !model.trim()}
                  onClick={() => save.mutate()}
                >
                  {save.isPending ? "正在验证模型…" : "验证并设为默认"}
                </button>
                {save.isSuccess && (
                  <span className={s.feedback} role="status">
                    模型已保存
                  </span>
                )}
              </div>
            </>
          )}
          {save.error && <Problem message={save.error.message} />}
        </fieldset>
      </section>
    </div>
  );
}

function ProjectForm({
  id,
  initial,
  catalog,
}: {
  id: number;
  initial: Preferences;
  catalog: Catalog;
}) {
  const client = useQueryClient(),
    [draft, setDraft] = useState(initial);
  const save = useMutation({
    mutationFn: () =>
      sendDesktop<Preferences>(
        "/checkouts/" + id + "/agent/settings",
        draft,
        "PUT",
      ),
    onSuccess: (next) => {
      setDraft(next);
      client.setQueryData(["project-prefs", id], next);
    },
  });
  function edit(fields: Partial<Preferences>) {
    save.reset();
    setDraft({ ...draft, ...fields });
  }
  return (
    <fieldset className={s.fields} disabled={save.isPending}>
      <div className={s.field}>
        <span>项目模型</span>
        <Menu
          label="项目模型"
          className={s.menu}
          value={draft.profile}
          options={[{ value: "", label: "沿用默认模型" }, ...choices(catalog)]}
          onChange={(profile) => edit({ profile })}
        />
      </div>
      <label className={s.field}>
        项目指引
        <textarea
          rows={3}
          maxLength={4000}
          value={draft.instructions}
          placeholder="这个仓库有哪些长期工作约定？"
          onChange={(e) => edit({ instructions: e.target.value })}
        />
      </label>
      <label>
        <input
          type="checkbox"
          checked={draft.use_memories}
          onChange={(e) => edit({ use_memories: e.target.checked })}
        />{" "}
        在项目对话中引用记忆
      </label>
      <label>
        <input
          type="checkbox"
          checked={draft.suggest_memories}
          onChange={(e) => edit({ suggest_memories: e.target.checked })}
        />{" "}
        允许 Agent 提出记忆建议
      </label>
      <div className={s.field}>
        <span>项目记忆</span>
        {draft.memories.length === 0 && <small>尚无已保存的记忆。</small>}
        {draft.memories.map((m, i) => (
          <div key={m.id} className={s.memory}>
            <textarea
              aria-label={"记忆 " + (i + 1)}
              maxLength={1200}
              rows={2}
              value={m.text}
              onChange={(e) =>
                edit({
                  memories: draft.memories.map((x) =>
                    x.id === m.id ? { ...x, text: e.target.value } : x,
                  ),
                })
              }
            />
            <div className={s.formActions}>
              <small>
                {m.source ? (
                  <Link href={"/local/" + id + "/agent?chat=" + m.source}>
                    来源会话 · {m.source.slice(0, 8)}
                  </Link>
                ) : (
                  "手动记录"
                )}
                {m.updated
                  ? " · " + new Date(m.updated).toLocaleString("zh-CN")
                  : ""}
              </small>
              <button
                className={s.textButton}
                onClick={() =>
                  edit({
                    memories: draft.memories.filter((x) => x.id !== m.id),
                  })
                }
              >
                移除
              </button>
            </div>
          </div>
        ))}
        <button
          className={s.textButton}
          disabled={draft.memories.length >= 160}
          onClick={() =>
            edit({
              memories: [
                ...draft.memories,
                { id: crypto.randomUUID(), source: "", text: "", updated: "" },
              ],
            })
          }
        >
          ＋ 添加记忆
        </button>
      </div>
      <div className={s.formActions}>
        <button
          className={d.primary}
          disabled={
            JSON.stringify(draft) === JSON.stringify(initial) ||
            draft.memories.some((m) => !m.text.trim())
          }
          onClick={() => save.mutate()}
        >
          {save.isPending ? "正在保存…" : "保存项目设置"}
        </button>
        {save.isSuccess && <span className={s.feedback}>已保存</span>}
      </div>
      {save.error && (
        <Problem
          message={save.error.message}
          retry={() =>
            void client.invalidateQueries({ queryKey: ["project-prefs", id] })
          }
        />
      )}
    </fieldset>
  );
}

function Projects({ catalog, repo }: { catalog: Catalog; repo?: string }) {
  const library = useLibrary(),
    items = library.data?.items.filter((i) => i.status === "ready") ?? [];
  const id = repo ?? String(items[0]?.id ?? "");
  const current = items.find((i) => String(i.id) === id);
  const query = useQuery({
    queryKey: ["project-prefs", Number(id)],
    queryFn: () => desktop<Preferences>("/checkouts/" + id + "/agent/settings"),
    enabled: !!current,
  });
  if (library.error) return <Problem message={library.error.message} />;
  if (library.isPending) return <LoadingState label="正在读取仓库…" />;
  return (
    <section className={s.section}>
      <h2>项目 Agent</h2>
      <div className={s.fields}>
        <div className={s.formActions}>
          {items.map((item) => (
            <Link
              className={String(item.id) === id ? d.primary : d.button}
              key={item.id}
              href={"/settings?tab=projects&repo=" + item.id}
              scroll={false}
            >
              {item.full_name}
            </Link>
          ))}
        </div>
        {!current && (
          <p className={s.note}>
            {items.length
              ? "请选择本地仓库。"
              : "克隆或导入仓库后，即可管理它的指引和记忆。"}
          </p>
        )}
      </div>
      {current &&
        (query.data ? (
          <ProjectForm
            key={id + "-" + query.data.revision}
            id={current.id}
            initial={query.data}
            catalog={catalog}
          />
        ) : query.error ? (
          <Problem message={query.error.message} />
        ) : (
          <LoadingState label="正在读取项目配置…" />
        ))}
    </section>
  );
}

export function AgentSettings({
  projects,
  repo,
}: {
  projects: boolean;
  repo?: string;
}) {
  const query = useQuery({
    queryKey: catalogKey,
    queryFn: () => desktop<Catalog>(endpoint),
  });
  if (query.error)
    return (
      <Problem
        message={query.error.message}
        retry={() => void query.refetch()}
      />
    );
  if (!query.data) return <LoadingState label="正在读取模型配置…" />;
  return projects ? (
    <Projects catalog={query.data} repo={repo} />
  ) : (
    <Models catalog={query.data} />
  );
}
