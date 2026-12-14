import { useState } from "react";
import m from "./ProjectMap.module.css";
import s from "./Dock.module.css";

interface Module {
  category: string;
  id: string;
  label: string;
  files: string[];
}
export interface Overview {
  project_type: string;
  description: string;
  modules: Module[];
  entries: string[];
  links: { source: string; target: string; kinds: string[]; count: number }[];
}

export function MapOverview({
  overview,
  languages,
  onModule,
  onFile,
}: {
  overview: Overview;
  languages: Record<string, number>;
  onModule: (id: string) => void;
  onFile: (path: string) => void;
}) {
  const [allModules, setAllModules] = useState(false);
  const [allLinks, setAllLinks] = useState(false);
  const { modules, entries, links, description } = overview;
  const byId = new Map(modules.map((g) => [g.id, g]));
  const types = Object.entries(languages)
    .filter(([, n]) => n)
    .map(([label]) => label);
  return (
    <div className={m.overview}>
      <section className={m.intro}>
        <h2>项目总览</h2>
        <p>
          {description ||
            (types.length
              ? "工作区包含" + types.join("、") + " 文件。"
              : "当前工作区中没有识别到支持分析的代码或网页文件。")}
        </p>
        {entries.length > 0 && (
          <div className={m.entry}>
            <strong>从这里读起</strong>
            {entries.slice(0, 3).map((p) => (
              <button key={p} onClick={() => onFile(p)}>
                {p}
              </button>
            ))}
          </div>
        )}
      </section>
      {modules.length > 0 && (
        <section>
          <h2>模块结构</h2>
          <div className={m.cards}>
            {(allModules ? modules : modules.slice(0, 6)).map((g) => (
              <button
                key={g.id}
                className={m.card}
                onClick={() => onModule(g.id)}
              >
                <strong>{g.label}</strong>
                <small>{g.files.length} 个文件</small>
                <code>
                  {g.id.startsWith(":")
                    ? g.files.slice(0, 2).join(" · ")
                    : g.id + "/"}
                </code>
              </button>
            ))}
          </div>
          {modules.length > 6 && (
            <button
              className={s.button}
              onClick={() => setAllModules(!allModules)}
            >
              {allModules
                ? "收起模块"
                : "查看全部 " + modules.length + " 个模块"}
            </button>
          )}
        </section>
      )}
      {modules.length > 1 && (
        <section>
          <h2>模块间依赖</h2>
          {links.length === 0 && (
            <p className={m.meta}>当前分析范围内未识别出跨模块引用。</p>
          )}
          {(allLinks ? links : links.slice(0, 4)).map((e) => (
            <div className={m.flow} key={JSON.stringify([e.source, e.target])}>
              <button onClick={() => onModule(e.source)}>
                {byId.get(e.source)?.label}
              </button>
              <span aria-label="指向">→</span>
              <button onClick={() => onModule(e.target)}>
                {byId.get(e.target)?.label}
              </button>
              <small>
                {e.kinds.join("、")} · {e.count} 处关系
              </small>
            </div>
          ))}
          {links.length > 4 && (
            <button className={s.button} onClick={() => setAllLinks(!allLinks)}>
              {allLinks ? "收起依赖" : "查看全部 " + links.length + " 条依赖"}
            </button>
          )}
        </section>
      )}
    </div>
  );
}
