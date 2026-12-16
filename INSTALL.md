# 安装 DevDock

这份指南供用户和能在本机运行命令的编程助手使用。目标是把 **DevDock 工作台** 装在当前电脑上。要用工作台部署其他仓库，请看[仓库部署指南](docs/ai-deployment.md)。

## 先确定安装位置

以普通用户操作。优先复用用户指定的 DevDock 工作副本，核对远端和工作区状态，不覆盖本地修改。已有目录与目标无关时，请换一个空目录。首次安装可在用户的项目目录执行以下命令。已解压源码包的用户直接进入包含 `scripts/setup.py` 的目录即可。

```sh
git clone https://github.com/hekeyas/DevDock.git
cd DevDock
```

如当前版本缺少对应安装脚本，先向用户说明版本差异。别擅自切分支、重置或清理目录。只补缺失的依赖。需要管理员权限、替换系统工具、停止其他程序或更换已有数据库时，先说明影响并征得同意。启动工作台无需登录 GitHub 或配置模型。

## Windows x64（预览版）

在 Windows PowerShell 或 PowerShell 中直接运行，无需 WSL、Make 或 Bash。建议安装在当前用户的私人目录。已有工作台时先运行 `python scripts/setup.py verify`，核对服务所在的目录后再复用。

| 依赖 | 说明 |
| --- | --- |
| Git for Windows、Python 3.9+、uv | 终端中应能使用 `git`、`python` 和 `uv`。uv 会按项目配置准备后端 Python 3.12 |
| Node.js 22、pnpm 10.26.2 | 已有 Node.js 时，可用 `npm.cmd install --global pnpm@10.26.2` 安装指定版本 |
| PostgreSQL 16 或 17 | 需要 `initdb.exe`、`pg_ctl.exe` 和 `postgres.exe`。安装助手会查找 PATH、PGBIN 和 Program Files 下的 PostgreSQL 目录。无需启动系统数据库服务 |
| 可选工具 | 编辑源码时安装桌面版 VS Code，连接 GitHub 时安装 GitHub CLI。本机模型设置见[工作台指南](docs/workbench.md#设置) |

在 DevDock 目录依次运行以下命令。环境检查会确认依赖和端口，首次启动需要联网下载依赖。

```powershell
python scripts/setup.py doctor
python scripts/setup.py setup
python scripts/setup.py verify
```

确认[工作台](http://127.0.0.1:3100/)、[API 与数据库](http://127.0.0.1:8100/api/v1/health)和[前端代理](http://127.0.0.1:3100/api/v1/health)三项均通过，再告知用户安装目录、访问地址和停止方法。运行 `python scripts/setup.py stop` 停止本目录启动的服务，保留数据。再次运行 `python scripts/setup.py setup` 即可启动。

- 安装助手在 `.local/postgres-win` 创建独立数据库，只监听 `127.0.0.1:5442`。若当前终端设置了 `DATABASE_URL`，请换用未设置该变量的终端。升级时沿用已有数据的 PostgreSQL 主版本。
- 端口 3100、8100 或 5442 已被占用时，先核实占用程序。启动失败可查看 `.local/setup.log`、`.local/postgres-win.log`、`.local/api.log`、`.local/checkouts.log` 和 `.local/web.log`。不要公开日志或密钥。
- 升级或移除前先停止工作台，备份整个 `.local/`（含数据库连接密钥 `postgres-win.key`）、`repositories/` 和自行修改的文件。请勿将这些数据提交到源码仓库。
- 通过「打开编辑器」进入工作台后，点击「打开 VS Code」并允许浏览器启动桌面应用。Windows 暂不支持 Agent 离线执行命令。可在「测试与提交」中核对并运行可信项目的测试，命令会直接在工作区执行。

## macOS 和 Linux

已有服务时先用 `make verify` 核实，复用前再核对服务的工作目录。旧版在前台用 `make dev` 启动的服务，需要在原终端停止。

### 1. 检查环境

运行 `make doctor`。它检查系统、命令、Node 版本、PostgreSQL 工具和两个端口，不安装软件，不启动数据库。若连检查命令也无法运行，先确认已安装 Make 和 Python 3.9+。

| 需要什么 | 缺少时怎么处理 |
| --- | --- |
| Git、Make、Bash、Python 3.9+、curl、tar、lsof、ps | 用本机已有的包管理器补齐缺项。Linux 的 ps 通常随 procps 提供 |
| Node.js 22、pnpm 10 | 优先使用现有版本管理器。进入 `frontend` 后运行 `pnpm --version`，应匹配 `package.json` 中的 10.26.2 |
| uv | 由 `uv sync --locked` 按 `backend/.python-version` 准备 Python 3.12。系统 Python 仅用于启动安装助手，无需替换 |
| PostgreSQL 16 | 安装服务端工具和客户端。macOS 可用 `brew install postgresql@16`。脚本会查找 PATH、pg_config、Linux 常用版本目录和 Homebrew，无需提前启动全局数据库 |

不要把口令、环境变量值或个人日志贴进对话。

默认使用仓库内的 `.local/postgres`，仅通过本地套接字访问。如果环境中已经设置 `DATABASE_URL`，安装助手会暂停。想用默认本地库，分别运行 `env -u DATABASE_URL make doctor` 和 `env -u DATABASE_URL make setup`。只有用户明确指定了专用外部数据库，才使用下文的手动流程。

### 2. 安装、启动、验收

```sh
make setup
make verify
```

`make setup` 安装锁定的前后端依赖，下载并校验编辑器，启动私有 PostgreSQL、执行迁移，随后在后台运行 API、仓库克隆任务和工作台。首次下载需要联网。启动阶段会等待约两分钟，重复执行会优先复用本目录已启动的服务。

`make verify` 会实际请求以下三个地址。任何一项失败都不能报告安装成功。

| 环节 | 通过条件 |
| --- | --- |
| [工作台](http://127.0.0.1:3100/) | 返回 200，页面标题包含 DevDock |
| [API 与数据库](http://127.0.0.1:8100/api/v1/health) | 数据库查询成功，返回 `{"status":"ready"}` |
| [前端代理](http://127.0.0.1:3100/api/v1/health) | 从工作台端口也能读到同一就绪状态 |

**交付给用户**时说明安装目录、验收结果、访问地址和停止方式。若有失败，说明失败环节、已完成的操作和可重试的下一步。不要把未配置的 GitHub 登录、编辑器或模型推理说成已验证。

### 3. 日常使用

- 在安装目录运行 `make stop` 停止本次后台服务，数据保留。再次运行 `make setup` 即可启动。升级前先保存工作、停止服务并备份数据。
- 想在终端前台运行，或编程助手退出时会回收后台进程，可依次运行 `make install` 和 `make dev`，保持终端打开。在另一个终端运行 `make verify`，回到原终端按 `Ctrl+C` 停止。
- 使用专用外部 PostgreSQL 时，在本机为前台启动进程设置 `DATABASE_URL`，格式为 `postgresql+psycopg://…`。`make dev` 会在目标库执行迁移。不要把连接串写进仓库。
- 打开工作台导入本地 Git 仓库。访问 GitHub 需要 `gh`。要启用图谱或 Agent，再按[模型设置指南](README.md#设置)选择本机 Codex 或其他模型。

### 遇到问题

| 现象 | 排查办法 |
| --- | --- |
| 3100 或 8100 已占用 | 先 `make verify`，用 `lsof -nP -iTCP:3100 -sTCP:LISTEN` 等确认占用者。不要按端口强制结束进程 |
| 依赖或编辑器下载失败 | 检查网络和磁盘空间后重新运行 `make setup`。不要跳过校验。已安装兼容编辑器时，可把 `DEVDOCK_CODE_SERVER` 设为其可执行文件的绝对路径 |
| 数据库未就绪 | 查看 `.local/postgres.log` 和 `.local/setup.log`。检查已有数据的 PG_VERSION 与工具主版本是否匹配。套接字路径过长时，选择较短的安装路径。保留已有数据目录 |
| 页面或代理异常 | 依次查看 `.local/api.log`、`.local/web.log`、`.local/checkouts.log`。处理具体错误后重试，确认 `make verify` 通过 |

如果要移除 DevDock，先停止服务并备份 `.local/`、`repositories/` 和自行修改的文件。安装目录可能含有用户仓库和未提交代码，请让用户决定如何处理。
