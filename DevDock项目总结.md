# DevDock 项目总结

DevDock 是一个面向开发者的本地 AI 代码仓库工作台。开发者可以从 GitHub 克隆仓库，或导入已有的本地工作区，查看 Git 历史、编辑代码，并让 Agent 针对当前仓库回答问题或生成修改补丁。编辑器、Git 和 Agent 使用同一份本地工作副本，因此用户可以直接核对 AI 读了哪些文件、建议改哪些行，以及修改后的 Git 差异。

## 一、已经实现的功能

| 模块 | 开发者可以完成的操作 |
| --- | --- |
| GitHub 与仓库管理 | 登录、退出和重新连接 GitHub，按语言或所有者浏览仓库，创建仓库并预览 README。克隆时可选择默认目录或自选目录，也可导入本地 Git 仓库和 worktree。 |
| Git 工作区 | 查看工作区和暂存区差异、切换分支、快进拉取，沿提交图查看分叉与合并。从更改列表可以直接打开对应文件。 |
| 项目编辑器 | macOS 和 Linux 通过 code-server 在浏览器中编辑，Windows 预览版可打开桌面版 VS Code。保存后可在工作台查看更改。 |
| 项目脉络图 | 从源码归纳功能和关联，沿着图谱核对代码位置。支持编辑、保存个人图谱，并导出 README 导航或独立交互网页。 |
| Agent 对话 | 工作台 Agent 和项目 Agent 支持侧栏、悬浮和专注模式。可切换历史会话、预览源码和补丁、查看本轮工具调用与项目记忆。 |
| 测试与提交 | 项目 Agent 识别仓库的测试和构建命令。用户确认后可运行检查、提交指定文件、将当前分支推送到 GitHub。 |
| 模型与项目设置 | 选择供应商、输入 API Key、获取模型列表并验证所选模型，也可使用已登录的本机 Codex CLI。工作台使用默认模型，各仓库可单独指定模型、项目指引和记忆。 |

## 二、技术架构

前端使用 **Next.js、TypeScript、Primer 和 TanStack Query**，后端使用 **FastAPI、SQLAlchemy 和 PostgreSQL**。后台进程处理克隆队列，避免大仓库下载占用一次页面请求。代码文件保存在本地 Git 工作区，数据库保存仓库记录、配置、会话与摘要。使用外部模型时，本轮选入上下文的源码会发给所配置的模型服务。

```mermaid
flowchart TD
    UI["浏览器工作台与 Agent 对话面板"] --> API["FastAPI"]
    API --> GH["GitHub CLI 与 GitHub API"]
    API --> DB["PostgreSQL"]
    DB --> Jobs["克隆任务进程"]
    Jobs --> Repo["本地 Git 工作区"]
    API --> Editor["code-server 或桌面版 VS Code"]
    Editor --> Repo
    API --> Agent["DeerFlow Harness 与模型"]
    Agent --> Tools["DevDock 按页面和仓库提供的工具"]
    Tools --> Graph["功能图谱和源码索引"]
    Tools --> Draft["内存草稿"]
    Draft --> Check["授权后在临时副本执行命令"]
    Check -->|结果和退出码| Agent
    Draft -->|用户确认补丁| Repo
```

DevDock 复用 DeerFlow Harness 的 Agent 工厂和 LangGraph 工具调用循环。DevDock 后端负责确定当前仓库、注册工具、校验参数和应用补丁。DeerFlow 网页与网关可以独立运行，使用 DevDock 的 Agent 只需可用的 Harness Python 环境。

## 三、两个 Agent 如何协作

以在编辑器里询问“这个项目从哪里启动”为例：

1. **工作台确定任务范围。** 当前页面绑定了仓库和打开的文件。工作台读取该页的 `SKILL.md`，依据 `allowed-tools` 确定这一轮能使用的工具。
2. **项目 Agent 独立查证。** 工作台可以通过 `task` 委派一次只读调查。项目 Agent 在该仓库范围内使用 `list_files` 查找路径，用 `read_file` 阅读 README 或配置，再沿文件中出现的引用寻找实际入口。
3. **结果回到原对话。** 项目 Agent 返回调查结果和所读文件，工作台据此作答。用户展开“本次上下文”，可以核对结论来自哪些文件。
4. **修改需求进入补丁流程。** 如果用户接着要求调整入口，工作台可将原始请求和当前文件交给项目会话。项目 Agent 先用 `plan` 制定计划，按需调用 `graph`、`search` 和文件工具，使用 `edit` 维护草稿。获得授权后，`run` 在离线副本中执行命令。模型根据输出修改草稿并重试，最后由用户审阅逐文件差异并点击“应用修改”。

应用补丁前，后端重新检查仓库路径、分支、HEAD 提交以及目标文件的内容摘要和模式。例如，在预览补丁后手动编辑了同一文件，旧建议会失效，需要基于新内容重新生成。当前单次建议最多涉及 8 个 UTF-8 文件，每个文件最多 48 KiB，建议有效期为 30 分钟。

## 四、记忆与上下文

| 信息 | 作用范围 | 示例与处理方式 |
| --- | --- | --- |
| 页面技能 | 当前页面 | 仓库详情页可以检查 Git 状态，编辑器页可以传递当前文件。页面切换后加载对应技能。 |
| 项目指引与记忆 | 单个本地仓库 | “这个仓库用 pnpm”可在后续新会话中引用。用户可直接保存，也可确认 Agent 提出的候选记忆，并在项目设置中编辑或删除。读取文件时还会结合所在目录的 `AGENTS.md` 或 `AGENTS.override.md`。 |
| 会话上下文 | 单条聊天 | 保存原始消息；对话变长时，将较早轮次压缩成摘要，与最近消息一起用于下次请求。新建聊天可以沿用项目约定，并从新的任务进度开始。 |

## 五、从脉络图追踪并修改代码

进入「本地仓库 → 仓库详情 → 项目脉络图」，点击「生成草稿」，项目模型会根据源码归纳用户能完成的任务和任务之间的关系。点选一个功能可查看它的上游和下游，按文件与行号核对模型提供的依据。初稿可能遗漏功能，也可能将相近操作合并。点击「编辑图谱」可以修改描述、增删功能及调整关联，保存为本地的「我的图谱」。重新生成草稿会保留个人版本。

点击「嵌入 README」可导出页内导航、独立交互网页、Mermaid 或 SVG。导出内容不含源码引用，发布前仍需检查功能描述中是否含有项目内部信息。参见 [README 示例](README.md#在-github-readme-中展示)。

静态分析也可单独浏览。HTML 站点按页面和目录分组，展示页面跳转、样式与脚本引用。依赖清单与脚本命令可在「分析详情」中展开。Python 使用标准库 AST，JavaScript 和 TypeScript 使用 TypeScript 编译器，Java 使用 Tree-sitter。静态分析无需运行目标项目。

在 DevDock 自身仓库选择「搜索全部符号」，输入 `ScopedConsole`，可沿「HTTP 请求」找到项目聊天的 POST 路由，查看处理函数 `project_request`，再沿其内部函数 `execute` 找到 `project_agent.ask`。点击「查看依据」可在图下方阅读对应的文件和行号。HTTP 边按方法和路径匹配，界面标为「推断」。

在功能说明中点击「交给项目 Agent」，可以把这个功能和上下游关系带入对话。直接提问时，项目 Agent 也会按问题检索已有图谱。图谱过期时只参考功能描述与关联，不沿用原来的代码位置。

选中函数后，点击「带入项目 Agent」，输入要修改的行为。Agent 收到选中节点、相邻关系及可读取的关联源码，回复中可查看实际读过的文件。应用补丁后，打开的脉络图会重新分析工作区。外部编辑导致版本变化时，可点击「重新分析」再选择节点。

当前静态分析支持 Vue 单文件组件、模板组件引用、约定路由推断，以及仓库内可解析的导入、直接调用、JSX 组件引用与常见 FastAPI 装饰器。动态派发、运行时注册、第三方库内部调用和任意路径别名可能缺失。每次最多扫描 500 个源码文件、总计 10 MiB，脉络图单文件读取上限为 256 KiB，源码超出范围计入跳过数。项目 Agent 的编辑补丁仍限制为单文件 48 KiB。

## 六、本地运行与源码入口

请先按[安装指南](INSTALL.md)准备依赖。Windows x64 预览版在 PowerShell 中运行 `python scripts/setup.py setup`。macOS 和 Linux 可在 DevDock 根目录运行以下命令。

```sh
make install
make dev
```

工作台默认运行在 `http://localhost:3100`，API 文档位于 `http://localhost:8100/docs`。需要指定 Agent 运行环境时，用 `DEVDOCK_DEERFLOW_PYTHON` 指向已安装 DeerFlow Harness 的 Python。

| 想了解的问题 | 建议从这里阅读 |
| --- | --- |
| 一次聊天请求怎样进入系统？ | [工作台与项目 API](backend/app/api/desktop.py) |
| 主 Agent 怎样选择工具、委派调查？ | [工作台 Agent](backend/app/services/workbench_agent.py) · [DeerFlow 运行入口](backend/app/services/deerflow_worker.py) |
| 怎么选取相关功能并验证草稿？ | [图谱检索](backend/app/services/agent_graph.py) · [项目任务](backend/app/services/agent_task.py) · [隔离命令](backend/app/services/agent_sandbox.py) · [任务测试](backend/tests/test_agent_task.py) |
| 哪些文件可读，补丁如何校验？ | [项目 Agent](backend/app/services/project_agent.py) |
| 对话和项目记忆怎样保存？ | [会话上下文](backend/app/services/chat_context.py) · [项目配置与记忆](backend/app/services/project_preferences.py) |
| 如何验证完整委派链路？ | [隔离仓库的工具循环测试](backend/tests/test_agent_tool_loop.py) |
