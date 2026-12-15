import { ChevronRightIcon, SearchIcon, XIcon } from "@primer/octicons-react";
import type { Preview } from "./AgentPreview";
import r from "./AgentRetrieval.module.css";

type Hit = {
  id: string;
  path: string;
  line: number;
  start: number;
  end: number;
  signals: string[];
  cited: boolean;
};
export type RetrievalResult = {
  version: string;
  files: number;
  rounds: number;
  ms: number;
  hits: Hit[];
};

type Props = {
  result: RetrievalResult;
  preview: (value: Preview) => void;
};

function Locations({ result, preview, items }: Props & { items: Hit[] }) {
  return (
    <ol className={r.locations}>
      {items.map((hit) => {
        const i = hit.path.lastIndexOf("/") + 1;
        return (
          <li key={hit.id}>
            <button
              type="button"
              onClick={() =>
                preview({
                  kind: "source",
                  path: hit.path,
                  line: hit.line,
                  version: result.version,
                })
              }
              title={hit.path + " · 检索片段 L" + hit.start + "–" + hit.end}
            >
              <span className={r.index}>{hit.id}</span>
              <span className={r.path}>
                <span>
                  <strong>{hit.path.slice(i)}</strong>{" "}
                  <span className={r.line}>L{hit.line}</span>
                </span>
                {i > 0 && (
                  <small dir="rtl">
                    <bdi>{hit.path.slice(0, i - 1)}</bdi>
                  </small>
                )}
              </span>
              <span className={r.signal}>{hit.signals.join(" · ")}</span>
              <ChevronRightIcon size={16} />
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function Metrics({ result }: Pick<Props, "result">) {
  return (
    <small
      className={r.metrics}
      title="仅统计检索耗时，不含构建图谱、网络和模型响应"
    >
      {result.files} 个文件 · {result.rounds > 1 && result.rounds + " 轮 · "}
      检索 {result.ms} ms
    </small>
  );
}

export function AnswerSources({ result, preview }: Props) {
  const cited = result.hits.filter((h) => h.cited);
  const other = result.hits.filter((h) => !h.cited);
  if (!result.hits.length) return null;
  return (
    <div className={r.sources}>
      {!!cited.length && (
        <>
          <div className={r.header}>
            <b>回答引用 · {cited.length}</b> <Metrics result={result} />
          </div>
          <Locations result={result} items={cited} preview={preview} />
        </>
      )}
      {!!other.length && (
        <details className={r.other}>
          <summary>
            检索候选 · {other.length}
            {!cited.length && <Metrics result={result} />}
          </summary>
          <Locations result={result} items={other} preview={preview} />
        </details>
      )}
    </div>
  );
}

export function SourceSearch({
  result,
  error,
  preview,
  close,
}: Omit<Props, "result"> & {
  result?: RetrievalResult;
  error: Error | null;
  close: () => void;
}) {
  return (
    <section className={r.search} aria-label="源码定位结果">
      <div className={r.header}>
        <b>
          <SearchIcon size={17} /> 本地定位
        </b>
        <span>不调用模型，不写入对话</span>
        <button
          aria-label="关闭定位结果"
          title="关闭定位结果"
          type="button"
          onClick={close}
        >
          <XIcon size={18} />
        </button>
      </div>
      {error ? (
        <p role="alert">{error.message}</p>
      ) : result ? (
        <>
          {result.hits.length ? (
            <Locations result={result} items={result.hits} preview={preview} />
          ) : (
            <p>
              {result.files
                ? "没有找到匹配的源码。试试函数名、界面文案或文件名。"
                : "当前图谱还没有可检索的源码文件。"}
            </p>
          )}
          <div className={r.footer}>
            {!!result.hits.length && <span>选择一项查看原文</span>}
            <Metrics result={result} />
          </div>
        </>
      ) : (
        <p role="status">正在查找相关代码…</p>
      )}
    </section>
  );
}
