import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  CopyIcon,
  DownloadIcon,
  MarkGithubIcon,
  XIcon,
} from "@primer/octicons-react";
import type { FunctionalReport } from "./FeatureMap";
import {
  readmeMap,
  imageName,
  readmeMarkdown,
  readmeCard,
  lists,
} from "./readmeMap";
import {
  navigation,
  navigationMarkdown,
  interactivePage,
  publishedPage,
} from "./readmeNavigation";
import s from "./Dock.module.css";
import m from "./MapReadme.module.css";

const formats = ["README 导航", "交互网页", "Mermaid", "SVG 卡片"] as const;

// Use a separate document so fragment navigation stays inside the preview.
function MapPreview({ html, web }: { html: string; web: boolean }) {
  const frame = useRef<HTMLIFrameElement>(null);
  useEffect(() => {
    const doc = web
      ? html
      : `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><style>
body{margin:18px;font:14px/1.6 system-ui;color:#222c3c;overflow-wrap:anywhere}
h3{margin-top:0}a[href]{color:#0969da;text-decoration:none}a[href]:hover{text-decoration:underline}
table{border-collapse:collapse;width:100%;table-layout:fixed}
td,th{border:1px solid #d1d9e0;padding:8px}
th{background:#f6f8fa}summary{cursor:pointer;color:#4c5d72}
details{margin:10px 0 24px}li{margin:5px 0}a[name]{scroll-margin-top:14px}
</style><body>${html}</body></html>`;
    const url = URL.createObjectURL(
      new Blob([doc], { type: "text/html;charset=utf-8" }),
    );
    frame.current!.src = url;
    return () => URL.revokeObjectURL(url);
  }, [html, web]);
  return (
    <iframe
      ref={frame}
      title="功能导航预览"
      className={m.frame}
      sandbox="allow-same-origin"
    />
  );
}

function download(name: string, source: string, type: string) {
  const url = URL.createObjectURL(
    new Blob([source], { type: type + ";charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function MapReadme({
  report,
  close,
}: {
  report: FunctionalReport;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const code = useRef<HTMLTextAreaElement>(null);
  const [focus, setFocus] = useState("");
  const [mode, setMode] = useState<(typeof formats)[number]>("README 导航");
  const [address, setAddress] = useState("");
  const svg = mode === "SVG 卡片",
    web = mode === "交互网页",
    native = mode === "README 导航";
  const website = publishedPage(address);
  const [details, setDetails] = useState(true);
  const [collapsed, setCollapsed] = useState(false);
  const [source, setSource] = useState(false);
  const [message, setMessage] = useState("");
  const map = useMemo(() => readmeMap(report, focus), [report, focus]);
  const nav = useMemo(() => navigation(map), [map]);
  const page = web ? interactivePage(nav) : "";
  const markdown = native
    ? navigationMarkdown(nav, "", collapsed)
    : web
      ? website
        ? navigationMarkdown(nav, website)
        : ""
      : readmeMarkdown(map, svg, details);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  async function copy() {
    try {
      await navigator.clipboard.writeText(markdown);
      setMessage("已复制 Markdown");
    } catch {
      setSource(true);
      setMessage("请手动复制已选中的内容");
      requestAnimationFrame(() => {
        code.current?.focus();
        code.current?.select();
      });
    }
  }
  return createPortal(
    <dialog
      className={m.dialog}
      aria-labelledby="readme-title"
      ref={dialog}
      onCancel={close}
    >
      <div className={m.layout}>
        <div className={m.top}>
          <strong id="readme-title">
            <MarkGithubIcon size={19} />
            嵌入 GitHub README
          </strong>
          <button aria-label="关闭" onClick={close}>
            <XIcon size={18} />
          </button>
        </div>
        <div className={m.content}>
          <div className={m.options}>
            <div className={m.toggle} role="group" aria-label="嵌入方式">
              {formats.map((format) => (
                <button
                  key={format}
                  aria-pressed={mode === format}
                  onClick={() => {
                    setMode(format);
                    setSource(false);
                    setMessage("");
                  }}
                >
                  {format}
                </button>
              ))}
            </div>
            <label>
              {native || web ? "首个功能" : "中心功能"}
              <select
                value={map.focus.id}
                onChange={(e) => {
                  setFocus(e.target.value);
                  setMessage("");
                }}
              >
                {map.tasks.map((task) => (
                  <option key={task.id} value={task.id}>
                    {task.title}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <p className={m.note}>
            {native ? (
              "粘贴到 README.md 即可使用。点击功能名跳到它的关系卡，再点左右两侧的功能继续查看。"
            ) : web ? (
              "下载 HTML 即可离线使用。发布到 GitHub Pages 等静态网站后，填入网页地址即可复制带功能链接的 Markdown。"
            ) : svg ? (
              <>
                下载 <code>{imageName}</code>，把它放在 README.md
                同一目录，再粘贴 Markdown。
              </>
            ) : (
              "直接把 Markdown 粘贴到 README.md。GitHub 会使用 Mermaid 自动排版，无需上传图片。"
            )}
          </p>
          {web && (
            <label className={m.address}>
              已发布的网页地址
              <input
                type="url"
                value={address}
                placeholder="https://example.github.io/project/feature-map.html"
                onChange={(e) => {
                  setAddress(e.target.value);
                  setMessage("");
                  setSource(false);
                }}
              />
              {address && !website && (
                <small role="alert">
                  请使用不带参数、账号或锚点的公开 HTTPS 地址。
                </small>
              )}
            </label>
          )}
          <div className={m.tools}>
            <span>
              {source
                ? "Markdown 源码"
                : native
                  ? "页内跳转预览 · 点击下方功能名试试"
                  : web
                    ? "交互预览 · 点击功能原地切换"
                    : svg
                      ? "卡片预览"
                      : "关系示意 · GitHub 排版可能不同"}
            </span>
            {markdown && (
              <button onClick={() => setSource(!source)}>
                {source ? "返回预览" : "查看代码"}
              </button>
            )}
          </div>
          {source ? (
            <textarea
              ref={code}
              className={m.code}
              readOnly
              aria-label="README 嵌入代码"
              value={markdown}
              spellCheck={false}
              onFocus={(e) => e.target.select()}
            />
          ) : native || web ? (
            <MapPreview html={web ? page : markdown} web={web} />
          ) : (
            <>
              <img
                className={m.card}
                alt={map.title + " · " + map.focus.title + "的功能图谱"}
                src={
                  "data:image/svg+xml;charset=utf-8," +
                  encodeURIComponent(readmeCard(map))
                }
              />
              {details &&
                lists(map).map((table) => (
                  <details key={table.name} className={m.table}>
                    <summary>
                      {table.name}（{table.rows.length}）
                    </summary>
                    <div>
                      <table>
                        <thead>
                          <tr>
                            {table.columns.map((c) => (
                              <th key={c}>{c}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {table.rows.map((r, i) => (
                            <tr key={i}>
                              {r.map((cell, j) => (
                                <td key={j}>{cell}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </details>
                ))}
            </>
          )}
          {native && (
            <label className={m.check}>
              <input
                type="checkbox"
                checked={collapsed}
                onChange={(e) => {
                  setCollapsed(e.target.checked);
                  setMessage("");
                }}
              />
              默认收起整张图谱，展开后可在 README 内连续跳转
            </label>
          )}
          {!native && !web && (
            <label className={m.check}>
              <input
                type="checkbox"
                checked={details}
                onChange={(e) => {
                  setDetails(e.target.checked);
                  setMessage("");
                }}
              />
              附上可展开的完整功能和关联清单
            </label>
          )}
          <p className={m.note}>
            来自{report.manual ? "我的图谱" : "模型草稿"}。
            {native || web
              ? "包含全部功能与关联。"
              : "每侧最多展示 3 个功能，+N 表示同方向的其他关联。"}
            导出不含源码引用。图谱更新后需重新导出。
          </p>
        </div>
        <div className={m.bottom}>
          <span role="status">{message}</span>
          <button
            className={web && !website ? s.primary : s.button}
            onClick={() =>
              web
                ? download("feature-map.html", page, "text/html")
                : svg
                  ? download(imageName, readmeCard(map), "image/svg+xml")
                  : download("feature-map.md", markdown, "text/markdown")
            }
          >
            <DownloadIcon />
            {web ? "下载 HTML" : svg ? "下载 SVG" : "下载 .md"}
          </button>
          <button
            className={markdown ? s.primary : s.button}
            onClick={copy}
            disabled={!markdown}
          >
            <CopyIcon />
            复制 Markdown
          </button>
        </div>
      </div>
    </dialog>,
    document.body,
  );
}
