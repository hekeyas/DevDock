# DevDock

DevDock 是一个本地 GitHub 仓库工作台。可以登录 GitHub、浏览或新建仓库，并将选中的仓库克隆到本机。网页使用 Next.js、TypeScript、Primer 和 TanStack Query，后端使用 FastAPI、SQLAlchemy 和 PostgreSQL。

## 启动

需要 Node.js 22、pnpm、uv、Git、GitHub CLI（`gh`）和 PostgreSQL 16 的命令行工具。在项目根目录运行以下命令。

```sh
make install
make dev
```

打开 [DevDock 工作台](http://localhost:3100)。启动脚本会执行数据库迁移。按 Ctrl+C 可以停止前端、API、后台任务和专用数据库。开发接口见 [API 文档](http://localhost:8100/docs)。

默认数据库使用项目内的 `.local/postgres`，通过 `.local/socket` 的私有 Unix 套接字连接。macOS 可以通过 Homebrew 安装 `postgresql@16`。已有 PostgreSQL 的环境也可以将 `DATABASE_URL` 设置为 `postgresql+psycopg://...`，指向专门给本项目使用的数据库。该模式下，数据库进程由外部管理。服务日志写入 `.local/`。

## GitHub 和本地仓库

1. 打开首页。已通过 `gh` 登录 github.com 的电脑会直接显示当前账号。点击「登录 GitHub」可通过设备码授权。从「设置 → 通用」选择「退出 GitHub」可退出 DevDock 并继续查看本地仓库。再次登录时可以授权其他账号，或选择「使用本机 GitHub CLI 账号」重新连接已有登录。
2. GitHub 仓库可以按主要语言或所有者分组，再结合名称搜索和可见性筛选。点击「克隆到本地」，选择「使用默认目录」或「自选目录」。点击「浏览…」可打开 macOS 的系统文件夹选择器，Linux 桌面使用已安装的 Zenity 或 KDialog。也可以输入绝对路径或以 `~/` 开头的路径。确认最终位置后点击「开始克隆」，任务页会显示进度。「本地仓库」可以按所有者或克隆状态分组，离线也能查看。
3. 初始父目录为项目内的 `repositories/`，可在首次设置前通过 `DEVDOCK_REPOS_DIR` 指定。点击「设置 → 通用」中的「修改目录」可保存新的默认值。每个工作副本存放在所选父目录下的 `<所有者>/<仓库名>/`，已克隆的项目按其记录的位置打开。克隆保留完整提交历史和 HTTPS origin，私有仓库使用本机 GitHub CLI 的授权。
4. 在仓库详情点击分支或将其拖到「当前分支」可切换工作区。首次选择远程分支会建立对应的本地跟踪分支。「提交历史」按父提交绘制最近 60 条可达提交，包含分叉、合并及分支位置。点击更改文件可查看工作区或暂存区的差异。
5. 在左侧「新建仓库」可用 Agent 起草名称、简介和 README。点击「采用草稿」后可继续编辑。勾选「添加 README 文件」可手写 Markdown，或载入已有的 .md 文件并预览。点击「创建仓库」后，DevDock 会将确认的内容写入当前 GitHub 个人账号下的新仓库。
6. 在左侧「导入仓库」选择本地 Git 文件夹，可直接使用现有工作区，也支持 Git worktree。选择「GitHub 地址」可以粘贴 HTTPS、SSH 地址或 owner/repo，然后选择本地克隆位置。

服务监听本机回环地址，文件保存在运行 DevDock 的电脑。仓库访问权限取决于当前 GitHub 账号和组织授权。设备码仅在授权期间显示，GitHub 凭据由本机 GitHub CLI 管理。使用子模块或 Git LFS 的仓库，可以在本地工作副本中按需初始化子模块或运行 `git lfs pull` 下载大文件内容。

## 项目编辑器

在仓库详情的更改文件旁点击编辑器图标，可以打开对应文件并查看差异。编辑器工具栏的「更改」面板读取同一工作目录，保存后自动刷新。

在「本地仓库」列表或仓库详情点击「打开编辑器」，DevDock 会启动随项目安装的 code-server，在浏览器里打开所选工作副本，无需安装桌面版 VS Code。左侧资源管理器可以打开文件，保存会写回本机。点「返回仓库」即可查看 Git 更改。

从编辑器菜单选择 **Terminal → New Terminal**，即可使用本机已有的编译器、解释器和项目脚本。首次在仓库中启动终端时，编辑器可能询问是否信任该项目。

`make install` 会安装锁定版本的编辑器。升级已有 DevDock 时也可以运行 `make install-editor` 单独安装。编辑器按需启动，默认设置、扩展和日志位于 `.local/editor/`，停止 DevDock 时会一并关闭。已有兼容的 code-server 时，可在启动前通过 `DEVDOCK_CODE_SERVER` 指定可执行文件。

## 项目脉络图

在仓库详情点击「项目脉络图」，搜索模块、函数、类或 FastAPI 路由。上游和下游可以逐层展开，每条边都可定位到源码行。跨前后端的 HTTP 请求按方法和路径静态匹配，图中标为「推断」。展开「脚本入口」可查看 package.json 和 pyproject.toml 声明的命令。

选中节点后点击「带入项目 Agent」并描述修改目标。查看补丁后点击「应用修改」，图会随工作区更新。分析范围和示例链路见[项目总结](DevDock项目总结.md)。

## 两个 Agent

两个 Agent 默认使用本机已登录的 Codex CLI。项目 Agent 会把选中的文本文件作为模型上下文。

- **工作台 Agent** 从右下角打开。聊天窗浮在仓库或编辑器上方，桌面端可拖动标题栏移开。点击收起按钮或在窗内按 Esc 可收起，再次打开可继续对话。切换页面和最大化内容时，聊天窗保留开合状态。
- **项目 Agent** 从本地仓库详情或编辑器工具栏打开，也可在同一悬浮窗顶部切换「工作台」和「项目」。它按问题选择当前仓库的文件，阅读类请求直接给出回答，修改类请求在窗内展示逐文件补丁。点击「应用修改」会把补丁写入当前工作区。建议生成后分支、提交或目标文件有变化时，可以重新生成。建议保留 30 分钟，每次最多修改 8 个 UTF-8 文件，每个文件最多 48 KiB。

在仓库详情或编辑器里，工作台可以调用 `task` 委派一次只读调查。子 Agent 使用该仓库的模型与指引，在独立上下文中调用 `list_files`、`read_file`，根据读取结果继续调查，最后将报告和文件名交回工作台。展开「本次上下文」可查看实际调用记录。需要修改时，点击「交给项目 Agent」进入项目会话，查看补丁并决定是否应用。

各业务页面的技能位于 `skills/pages/<名称>/SKILL.md`。`backend/app/services/page_skills.py` 将页面路由映射到技能。切换页面时工作台读取技能文件，聊天顶部可展开「当前页面」查看可用工具。每次请求都使用对应文件的说明和 `allowed-tools`，执行操作时核对页面及技能版本。

## 设置

通用设置集中管理 GitHub 账号、默认克隆目录和本地工具检测。模型连接位于 [Agent 配置](http://localhost:3100/settings?tab=agents)。

工作台和项目 Agent 使用 DeerFlow Harness 的 `create_deerflow_agent` 执行结构化请求。优先用 `DEVDOCK_DEERFLOW_PYTHON` 指定 SDK 解释器；也支持后端环境内安装的 Harness，或相邻的 `../deer-flow/backend/.venv/bin/python`。无需启动 DeerFlow 网页或网关。DevDock 限定可用工具，处理补丁确认与落盘。

首次在新电脑启用 Agent，可从 DevDock 根目录准备本版本使用的外部运行环境。需要 Python 3.12，若已有兼容环境，可直接设置解释器路径。

```sh
git clone https://github.com/bytedance/deer-flow.git ../deer-flow
git -C ../deer-flow checkout --detach 83f1776cb11f88bad568ad06c597bf9e2c685d16
(cd ../deer-flow/backend && uv sync --locked --no-dev --python 3.12)
```

在「模型供应商」中选择服务，输入 API Key，点击「测试连接并获取模型」。选中模型后，DevDock 用一条结构化请求验证模型并保存为默认值。自定义兼容服务可指定 Base URL；未开放模型目录的服务可手动填写模型 ID。凭据和模型库使用本机 Fernet 密钥加密，新文件位于 `.local/agent-settings.enc` 与 `.local/agent-settings.key`。两者均仅当前用户可读写，请一并备份。已有配置仍可读取，原来的明文配置文件应按密钥文件管理。

在仓库详情点击「项目指引与记忆」。项目模型、指引及记忆按本地仓库隔离。项目 Agent 按当前文件所在目录读取适用的 AGENTS.md 或 AGENTS.override.md，并选取最多六条项目记忆。支持手动添加、编辑和删除，也可在项目聊天发送「记住：……」，或确认回复中的候选记忆。

会话与摘要保存在本机数据库。在悬浮窗切换会话或新建对话，每条回复的「本次上下文」展示使用的历史、项目资料及文件。较早的消息会在调用时压缩为摘要，界面仍保留原始对话。项目聊天「记忆」菜单可分别设置本会话是否引用已有记忆、是否生成候选。

## 源码入口

| 位置 | 职责 |
| --- | --- |
| `frontend/src/app/` | 仓库布局和页面路由 |
| `frontend/src/features/` | 仓库操作、设置页与 Agent 对话 |
| `frontend/src/lib/api/` | TypeScript 数据契约和同源 API 调用 |
| `backend/app/api/` | FastAPI 路由和 Pydantic 模型 |
| `backend/app/services/github.py` | GitHub CLI 登录、仓库列表及创建 |
| `backend/app/services/local_git.py` | Git 克隆、本地状态、历史和快进拉取 |
| `backend/app/jobs/checkouts.py` | 处理持久化的克隆队列，记录进度和结果 |
| `backend/app/services/agent_model.py` | 通过 Codex CLI 或兼容 API 调用已配置的模型 |
| `backend/app/db/` | SQLAlchemy 模型和数据库连接 |
| `backend/migrations/` | Alembic 迁移 |

## 检查

```sh
(cd backend && .venv/bin/python -m unittest discover -s tests)
(cd frontend && pnpm typecheck && pnpm build)
```
