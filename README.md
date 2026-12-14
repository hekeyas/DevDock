# DevDock

**从源码到图谱，一气呵成。**

DevDock 把仓库源码整理成一张可编辑的功能图谱。选中一个功能，就能看到它依赖哪些操作、又会影响哪些流程。沿着关联可以回到对应的文件和代码行，也可以请项目 Agent 起草修改，逐个文件审阅差异。

**官网** [https://68.233.124.141/](https://68.233.124.141/)　·　[本地安装](#启动)　·　[图谱导出示例](#在-github-readme-中展示)　·　[工作台指南](docs/workbench.md)

## 先试试功能图谱

选一个起点，在官网查看 DevDock 自身的功能关系。点击任意一侧的卡片，图谱就会以它为中心重新展开。

| 想了解什么 | 从这里进入 |
| --- | --- |
| 打开一个仓库之后，能做哪些事？ | [本地仓库](https://68.233.124.141/?feature=local#graph) |
| 图谱里的关联从哪里来，怎样核对源码？ | [项目脉络图](https://68.233.124.141/?feature=map#graph) |
| 怎样把一段代码交给 AI，再审阅它的改动？ | [项目 Agent](https://68.233.124.141/?feature=agent#graph) |

官网使用示例数据，无需登录，也不会读取你的仓库。要分析自己的项目，请在本地启动工作台。

也可以试试[退了两件，入库三件？](https://68.233.124.141/#features) 同一订单分两次退货，第一条入库消息又被投递了一次。在「重放消息」里切换去重规则，看看为什么按订单号去重反而会漏记第二次退货。

## 启动

在 macOS 或 Linux 上准备以下工具。

| 用途 | 依赖 |
| --- | --- |
| 仓库与启动脚本 | Git、GitHub CLI（`gh`）、Make、Bash |
| 前端 | Node.js 22、pnpm 10（项目指定 10.26.2） |
| 后端 | Python 3.12 或 3.13、uv |
| 数据库 | PostgreSQL 16 服务端和命令行工具，或已有的 PostgreSQL 实例 |

```sh
git clone https://github.com/hekeyas/DevDock.git
cd DevDock
make install
make dev
```

`make install` 会安装前后端依赖并下载浏览器编辑器。启动后打开 [本地工作台](http://localhost:3100)，选择「导入仓库」打开已有 Git 目录或 worktree。也可以登录 GitHub，选择仓库并克隆到本机。按 `⌘ K` 或 `Ctrl K` 可以快速跳转，回到启动终端按 `Ctrl+C` 停止服务。

默认数据库保存在 `.local/postgres`，通过私有 Unix 套接字连接。macOS 可用 Homebrew 安装 `postgresql@16`。若使用已有数据库，请在 `make dev` 前将 `DATABASE_URL` 设为 DevDock 专用数据库的 `postgresql+psycopg://...` 地址。启动脚本会执行迁移，日志保存在 `.local/`。

浏览 Git 历史、查看差异、编辑文件和查看静态依赖都可以先试用。生成 AI 图谱或使用 Agent 前，请完成[模型配置](#设置)。

## 项目脉络图

1. **生成草稿**　在「本地仓库」打开项目，进入「项目脉络图」，点击「生成草稿」。模型会归纳主要流程、功能和直接关联。初稿可能合并相近操作，也可能漏掉动态调用。
2. **核对关系**　点选功能查看上下游，在关联详情中检查两端的源码位置。用「按主题」浏览概览，切换「全部操作」查看未折叠的条目。查看已有图谱无需再次调用模型。
3. **保存自己的版本**　点击「编辑图谱」，调整名称、流程、功能和关联方向，再点「保存图谱」。个人版本保存在本机数据库。重新生成草稿会保留你的修改，只有确认「替换我的图谱」才会覆盖个人版本。

如果你关心某条关系为什么缺失，可以查看「分析记录」里的源码覆盖范围和被略过的原因，再按需使用「详细生成」或「复核并更新」。详见[分析范围与校验规则](docs/workbench.md#分析与校验)。

### 在 GitHub README 中展示

点击「嵌入 README」。有「我的图谱」时优先导出已保存的个人版本，否则使用模型草稿。

| 格式 | 读者看到什么 | 如何发布 |
| --- | --- | --- |
| README 导航 | 点击功能名，在同一份 README 中跳到对应的关系卡 | 选择起始功能，复制 Markdown 并粘贴到 README |
| 交互网页 | 点击邻近功能，在原位置切换图谱中心 | 下载 `feature-map.html` 离线打开，或发布到 [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) 后，在导出面板填入 HTTPS 地址并复制链接 |
| Mermaid / SVG 卡片 | 一张适合快速浏览的静态概览 | 粘贴 Mermaid 代码，或把 `feature-map.svg` 和 README 放在同一目录 |

GitHub 会[过滤 README 中的脚本](https://github.com/github/markup)，所以页内导航使用[自定义锚点](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#custom-anchors)。展开下面的示例，试着从「编辑图谱」跳到「保存图谱」，再进入「嵌入 README」。

<!-- devdock-map:start -->

<details><summary>浏览功能图谱 · 5 个功能 · 5 条关联</summary>

<h3><a name="dd-1wh9l9i"></a>图谱编辑与分享 · 功能图谱</h3>

<p><strong>5 个功能 · 5 条关联</strong>　点击功能查看上下游，沿两侧链接继续浏览。</p>

<p><strong>主要流程</strong>　<a href="#dd-1wh9l9i-9bosyq">生成草稿</a> → <a href="#dd-1wh9l9i-pp9tbd">编辑图谱</a> → <a href="#dd-1wh9l9i-l5rqqp">保存图谱</a> → <a href="#dd-1wh9l9i-d7nfak">嵌入 README</a></p>

<p><strong>项目脉络图</strong>　<a href="#dd-1wh9l9i-9bosyq">生成草稿</a> · <a href="#dd-1wh9l9i-93xz92">查看源码</a> · <a href="#dd-1wh9l9i-pp9tbd">编辑图谱</a> · <a href="#dd-1wh9l9i-l5rqqp">保存图谱</a> · <a href="#dd-1wh9l9i-d7nfak">嵌入 README</a></p>

<p><a name="dd-1wh9l9i-pp9tbd"></a><strong>编辑图谱</strong>　<a href="#dd-1wh9l9i">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-1wh9l9i-9bosyq">生成草稿</a></td>
<td align="center"><strong>编辑图谱</strong><br>调整功能、主题、主要步骤和有方向的关联。</td>
<td><a href="#dd-1wh9l9i-l5rqqp">保存图谱</a></td>
</tr></tbody></table>
<details><summary>查看 2 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-1wh9l9i-9bosyq">生成草稿</a>　打开草稿 · 将草稿中的功能和关联载入编辑器。</li>
<li>影响 <a href="#dd-1wh9l9i-l5rqqp">保存图谱</a>　保存修改 · 将当前版本设为默认展示的个人图谱。</li>
</ul></details>

<p><a name="dd-1wh9l9i-9bosyq"></a><strong>生成草稿</strong>　<a href="#dd-1wh9l9i">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right">—</td>
<td align="center"><strong>生成草稿</strong><br>根据仓库源码，归纳主要功能和使用流程。</td>
<td><a href="#dd-1wh9l9i-93xz92">查看源码</a><br><a href="#dd-1wh9l9i-pp9tbd">编辑图谱</a><br><a href="#dd-1wh9l9i-d7nfak">嵌入 README</a></td>
</tr></tbody></table>
<details><summary>查看 3 条关联的动作与影响</summary>
<ul>
<li>影响 <a href="#dd-1wh9l9i-93xz92">查看源码</a>　核对依据 · 从模型归纳的功能进入相关代码。</li>
<li>影响 <a href="#dd-1wh9l9i-pp9tbd">编辑图谱</a>　打开草稿 · 将草稿中的功能和关联载入编辑器。</li>
<li>影响 <a href="#dd-1wh9l9i-d7nfak">嵌入 README</a>　直接导出 · 未保存个人版本时，可以直接展示模型草稿。</li>
</ul></details>

<p><a name="dd-1wh9l9i-93xz92"></a><strong>查看源码</strong>　<a href="#dd-1wh9l9i">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-1wh9l9i-9bosyq">生成草稿</a></td>
<td align="center"><strong>查看源码</strong><br>核对功能和关联两端的实现位置。</td>
<td>—</td>
</tr></tbody></table>
<details><summary>查看 1 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-1wh9l9i-9bosyq">生成草稿</a>　核对依据 · 从模型归纳的功能进入相关代码。</li>
</ul></details>

<p><a name="dd-1wh9l9i-l5rqqp"></a><strong>保存图谱</strong>　<a href="#dd-1wh9l9i">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-1wh9l9i-pp9tbd">编辑图谱</a></td>
<td align="center"><strong>保存图谱</strong><br>将修改保存在本机，重新生成草稿也能保留。</td>
<td><a href="#dd-1wh9l9i-d7nfak">嵌入 README</a></td>
</tr></tbody></table>
<details><summary>查看 2 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-1wh9l9i-pp9tbd">编辑图谱</a>　保存修改 · 将当前版本设为默认展示的个人图谱。</li>
<li>影响 <a href="#dd-1wh9l9i-d7nfak">嵌入 README</a>　导出个人版本 · 根据已保存的图谱生成 README 组件。</li>
</ul></details>

<p><a name="dd-1wh9l9i-d7nfak"></a><strong>嵌入 README</strong>　<a href="#dd-1wh9l9i">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-1wh9l9i-9bosyq">生成草稿</a><br><a href="#dd-1wh9l9i-l5rqqp">保存图谱</a></td>
<td align="center"><strong>嵌入 README</strong><br>生成可在 README 中逐项浏览的功能导航，或下载独立交互网页。</td>
<td>—</td>
</tr></tbody></table>
<details><summary>查看 2 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-1wh9l9i-9bosyq">生成草稿</a>　直接导出 · 未保存个人版本时，可以直接展示模型草稿。</li>
<li>来自 <a href="#dd-1wh9l9i-l5rqqp">保存图谱</a>　导出个人版本 · 根据已保存的图谱生成 README 组件。</li>
</ul></details>

</details>

<!-- devdock-map:end -->

导出内容不含源码引用，但功能名称和描述可能包含内部信息。发布前请检查内容。图谱更新后，需要重新导出并替换包含首尾 `devdock-map` 注释的完整区块，同时更新用到的 HTML 或 SVG 文件。

## 设置

生成图谱和使用 Agent 都需要 DeerFlow Harness。首次使用时，在 DevDock 根目录准备兼容版本的运行环境。

```sh
git clone https://github.com/bytedance/deer-flow.git ../deer-flow
git -C ../deer-flow checkout --detach 83f1776cb11f88bad568ad06c597bf9e2c685d16
(cd ../deer-flow/backend && uv sync --locked --no-dev --python 3.12)
```

如果已有兼容环境，可在启动前设置 `DEVDOCK_DEERFLOW_PYTHON` 指向该环境的 Python。无需启动 DeerFlow 网页或网关。默认使用本机已登录的 Codex CLI，也可以在 [Agent 配置](http://localhost:3100/settings?tab=agents) 选择其他模型服务并测试连接。

**数据范围**　工作台和编辑器直接使用你选中的本地目录。使用远程模型时，生成图谱或向 Agent 提问会将相关源码发给所选服务。小型项目的图谱分析可能包含索引范围内的全部非空行。请先确认仓库的数据使用要求。AI 建议的补丁需要你点击「应用修改」才会写入工作区。

## 开发与部署

| 入口 | 内容 |
| --- | --- |
| [工作台指南](docs/workbench.md) | 仓库管理、编辑器、快捷键、分析范围和 Agent 设置 |
| [项目架构与源码入口](DevDock项目总结.md) | 前后端协作、工具调用、上下文和源码索引 |
| [功能图谱生成](backend/app/services/map_agent.py) · [手动编辑](backend/app/services/map_edits.py) | 基于源码生成草稿、校验引用和保存个人版本 |
| [图谱界面](frontend/src/features/FeatureMap.tsx) · [README 导出](frontend/src/features/MapReadme.tsx) | 功能浏览、关联展示和导出 |
| [官网部署](site/README.md) | 单独部署静态介绍页，配置公网 IP 证书和自动续期 |

前端使用 Next.js、TypeScript、Primer 和 TanStack Query。后端使用 FastAPI、SQLAlchemy 和 PostgreSQL，启动后可查看 [API 文档](http://localhost:8100/docs)。仅开发工作台时无需安装 Go。

## 检查

```sh
(cd backend && .venv/bin/python -m unittest discover -s tests)
(cd frontend && pnpm test:readme && pnpm typecheck && pnpm build)
# 仅检查独立官网时需要 Go 1.26 或更高版本
(cd site && go test ./...)
```
