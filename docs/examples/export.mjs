// Run with Node 22 from the repo root: node --experimental-strip-types docs/examples/export.mjs
// This curated tour uses the same three exporters as the workbench.
import { readFileSync, writeFileSync } from "node:fs";
import {
  readmeMap,
  readmeCard,
} from "../../frontend/src/features/readmeMap.ts";
import {
  navigation,
  navigationMarkdown,
  interactivePage,
} from "../../frontend/src/features/readmeNavigation.ts";

const areas = [
  [
    "repo",
    "导入仓库",
    "认识项目",
    "打开现有 Git 目录或 worktree，也可以从 GitHub 克隆。",
  ],
  [
    "map",
    "功能图谱",
    "认识项目",
    "按用户能完成的任务梳理流程，点开功能查看它的来源和影响。",
  ],
  [
    "source",
    "查看源码",
    "认识项目",
    "沿着有依据的关联查看文件和行号，核对图上的说法。",
  ],
  [
    "editor",
    "代码编辑器",
    "认识项目",
    "在浏览器里查看、编辑本机文件，也可以打开终端。",
  ],
  [
    "edit",
    "编辑图谱",
    "整理与分享",
    "给功能改名、补充遗漏的关联，把校订结果保存在本机。",
  ],
  [
    "share",
    "嵌入 README",
    "整理与分享",
    "导出页内导航、离线交互网页、Mermaid 或 SVG。",
  ],
  [
    "agent",
    "项目 Agent",
    "修改与验证",
    "根据目标查图谱、读源码、制定计划，在草稿中试改。",
  ],
  [
    "run",
    "验证草稿",
    "修改与验证",
    "授权后在离线副本中执行命令。模型可以根据输出修正草稿并复测。",
  ],
  [
    "review",
    "审阅补丁",
    "修改与验证",
    "核对逐行差异，确认应用后才会写入真实工作区。",
  ],
  [
    "git",
    "测试与提交",
    "修改与验证",
    "在工作区运行检查，选定文件、核对分支，再确认提交或推送。",
  ],
].map(([id, title, group, text]) => ({ id, title, group, text }));

const connections = [
  ["repo", "map", "分析源码", "先浏览本地线索，需要功能草稿时再调用模型。"],
  ["repo", "editor", "打开工作区", "编辑器直接使用导入的目录。"],
  ["map", "source", "核对依据", "从功能说明或关联跳到对应的源码片段。"],
  ["source", "editor", "继续阅读", "打开对应文件，查看前后文。"],
  ["map", "edit", "校订草稿", "调整功能、主题、主流程和关系方向。"],
  ["edit", "map", "保存图谱", "个人版本优先显示，重新生成草稿会保留它。"],
  [
    "map",
    "share",
    "导出图谱",
    "优先导出已保存的个人版本，也可直接使用模型草稿。",
  ],
  [
    "map",
    "agent",
    "带入功能与上下游",
    "从选中功能开始查证，图谱过期时重新核实源码位置。",
  ],
  [
    "editor",
    "agent",
    "带入当前文件",
    "结合文件内容和所在目录的项目指引处理请求。",
  ],
  [
    "agent",
    "run",
    "试跑与纠错",
    "Agent 根据项目选择验证方式，命令执行前由你授权。",
  ],
  [
    "agent",
    "review",
    "生成逐行差异",
    "即使无法运行验证，仍可先检查草稿，留意未验证的部分。",
  ],
  [
    "run",
    "review",
    "对照执行结果",
    "在补丁上方展开任务记录，核对命令、耗时和退出码。",
  ],
  ["review", "git", "应用修改", "检查当前工作区，确认要纳入提交的文件。"],
  [
    "repo",
    "git",
    "检查已有改动",
    "也能直接操作工作区，无需生成补丁或调用模型。",
  ],
].map(([source, target, label, description]) => ({
  source,
  target,
  label,
  description,
}));

const map = readmeMap(
  {
    purpose: {
      title: "DevDock",
      text: "从图谱或编辑器发起任务，在副本里验证，在工作区里确认。",
    },
    areas,
    connections,
    flow: ["repo", "map", "agent", "review", "git"].map((id) => ({ id })),
  },
  "agent",
);
const nav = navigation(map);
const file = (path) => new URL(path, import.meta.url);
const readme = file("../../README.md");
const source = readFileSync(readme, "utf8");
const block = /<!-- devdock-map:start -->[\s\S]*?<!-- devdock-map:end -->/g;
if (source.match(block)?.length !== 1)
  throw new Error("Expected one map block in README.md");
writeFileSync(file("feature-map.svg"), readmeCard(map) + "\n");
writeFileSync(file("feature-map.html"), interactivePage(nav) + "\n");
writeFileSync(
  readme,
  source.replace(block, () => navigationMarkdown(nav, "", true).trimEnd()),
);
