"""Task-local graph, working draft and observed command results for the model loop."""

import json
import shlex

from app.services import agent_model, agent_progress, agent_sandbox, local_git
from app.services.agent_files import MAX_FILE, eligible, snapshot
from app.services.agent_tools import Tool, Toolset
from app.services.errors import DesktopError


def parse(argument):
    try:
        data = json.loads(argument)
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (ValueError, RecursionError):
        raise DesktopError("argument 应为一个 JSON 对象字符串。", 422) from None


class ProjectTask:
    def __init__(
        self, root, paths, graph, files, reader, *, retrieval, editable, executable
    ):
        self.root = root
        self.paths = paths
        self.graph = graph
        self.files = files
        self.reader = reader
        self.steps = []
        self.lookups = []
        self.drafts = {}
        self.commands = []
        self.grant = None
        self.last_tested = None
        self.sandbox = agent_sandbox.backend() if executable else None
        capabilities = {
            "plan": Tool(
                "提出或更新任务计划。每行一步，包含完成条件和验证办法。", self.plan
            ),
            "graph": Tool(
                "按功能名称、功能 ID、路径或关键词查图谱，返回上游、下游和代码依据。",
                self.lookup,
            ),
            "list_files": Tool("按路径关键词列出仓库文件。", self.list_files),
            "retrieve": Tool(
                "按功能描述、标识符或关键词检索原始源码和关联位置。可追加两次，每次最多三个文件，跳过已改草稿。",
                lambda query: retrieval.retrieve(query, drafts=self.drafts),
            ),
            "search": Tool(
                "在项目文本和草稿中搜索字面关键词，返回匹配行。", self.search
            ),
            "read_file": Tool(
                "按仓库相对路径阅读当前草稿或原文件和目录指引。", self.read
            ),
        }
        if retrieval is None:
            del capabilities["retrieve"]
        if editable:
            capabilities["edit"] = Tool(
                '在内存中试改，不写真实文件。argument 为 JSON 字符串 {"path":"相对路径","find":"唯一原文","content":"替换内容"}。'
                '省略 find 可新建或整文件改写；删除用 {"path":"路径","delete":true}。现有文件先 read_file。',
                self.edit,
                120000,
            )
        if self.sandbox:
            capabilities["run"] = Tool(
                '在离线临时副本中执行一条命令。argument 为 JSON 字符串 {"argv":["程序","参数"],"cwd":"."}。'
                "每次从当前草稿创建新副本，不保留命令生成的文件。只能通过 edit 修改草稿。用户确认后执行。"
                "根据 exit 和 output 判断结果，失败可修改后重试。禁止请求真实提交、推送、部署或凭据。",
                self.run,
                4096,
            )
        self.tools = Toolset(capabilities, limit=24)

    def plan(self, argument):
        steps = [line.strip() for line in argument.splitlines() if line.strip()]
        if not 1 <= len(steps) <= 8 or any(len(s) > 180 for s in steps):
            raise DesktopError("请给出 1 到 8 个简短步骤。", 422)
        self.steps = steps
        agent_progress.plan(steps)
        agent_progress.note("已制定计划 · " + steps[0])
        return {"steps": steps}

    def lookup(self, argument):
        result = self.graph.lookup(argument)
        self.lookups.append(
            {
                "query": argument[:120],
                "tasks": [item["title"] for item in result["tasks"]],
            }
        )
        return result

    def list_files(self, query):
        matches = [
            p
            for p in dict.fromkeys([*self.paths, *self.drafts])
            if self.drafts.get(p, "") is not None and query.casefold() in p.casefold()
        ]
        return {"total": len(matches), "paths": matches[:120]}

    def read(self, path):
        if path in self.drafts:
            return {"path": path, "draft": True, "content": self.drafts[path]}
        return self.reader(path)

    def search(self, query):
        needle = query.strip().casefold()
        if not needle:
            raise DesktopError("请指定搜索关键词。", 422)
        hits = []
        scanned = 0
        for path in dict.fromkeys([*self.drafts, *self.paths]):
            if scanned >= 12 * 1024 * 1024 or len(hits) >= 25:
                return {"matches": hits, "truncated": True}
            try:
                value = (
                    self.drafts[path]
                    if path in self.drafts
                    else snapshot(self.root, path, limit=256 * 1024)[0]
                )
            except DesktopError:
                continue
            if not value:
                continue
            scanned += len(value.encode())
            for line, row in enumerate(value.splitlines(), 1):
                if needle in row.casefold():
                    hits.append({"path": path, "line": line, "text": row.strip()[:220]})
                    if len(hits) == 25:
                        break
        return {"matches": hits, "truncated": len(hits) >= 25}

    def edit(self, argument):
        if not self.steps:
            raise DesktopError("请先用 plan 列出任务步骤和验证办法。", 422)
        data = parse(argument)
        path = data.get("path")
        if not isinstance(path, str) or not eligible(path):
            raise DesktopError("无效或受保护的草稿路径。", 422)
        if path not in self.drafts and len(self.drafts) >= 8:
            raise DesktopError("本轮最多修改 8 个文件。", 422)
        original, _ = snapshot(self.root, path)
        if original is not None and self.files.get(path) != original:
            raise DesktopError("请先用 read_file 读取未变更的原文件。", 409)
        if original is None and (
            path in self.paths
            or local_git.run_git(
                self.root, "check-ignore", "-q", "--", path, check=False
            ).returncode
            == 0
        ):
            raise DesktopError("文件已移除或被忽略。", 409)
        old = self.drafts.get(path, original)
        new = data.get("content")
        if data.get("delete") is True and set(data) == {"path", "delete"}:
            new = None
        elif not isinstance(new, str) or set(data) - {"path", "content", "find"}:
            raise DesktopError("请给出文本 content 或明确指定 delete。", 422)
        if "find" in data:
            find = data["find"]
            if not old or not isinstance(find, str) or not find or old.count(find) != 1:
                raise DesktopError(
                    "原文必须在当前草稿中恰好出现一次，请重新读取。", 409
                )
            new = old.replace(find, new, 1)
        if new is not None and (len(new.encode()) > MAX_FILE or "\0" in new):
            raise DesktopError("草稿只支持 48 KiB 以内的文本。", 422)
        if new == original:
            self.drafts.pop(path, None)
        else:
            self.drafts[path] = new
        agent_progress.note("已更新临时草稿 · " + path)
        return {"path": path, "changed": list(self.drafts), "saved_to_worktree": False}

    def run(self, argument):
        if not self.steps:
            raise DesktopError("请先用 plan 列出步骤及验证办法。", 422)
        if len(self.commands) >= 5 or self.grant == "deny":
            raise DesktopError("本轮命令执行已结束，请根据已有证据汇总。", 403)
        data = parse(argument)
        cwd, argv = data.get("cwd", "."), data.get("argv")
        if (
            not isinstance(cwd, str)
            or (cwd != "." and not eligible(cwd))
            or not isinstance(argv, list)
            or not 1 <= len(argv) <= 48
            or any(not isinstance(s, str) or "\0" in s for s in argv)
            or not argv[0]
            or argv[0].startswith("-")
            or set(data) - {"cwd", "argv"}
        ):
            raise DesktopError("请提供 argv 字符串数组及仓库相对目录 cwd。", 422)
        label = shlex.join(argv)
        if any(
            c in label for c in ("\x1b", "\r", "\u202e", "\u202d", "\u202b", "\u202a")
        ):
            raise DesktopError("命令包含无法安全展示的控制字符。", 422)
        if self.grant != "task":
            timeout = min(90, agent_model.remaining_seconds() - 30)
            if timeout <= 0:
                raise DesktopError("剩余时间不足，已跳过验证。", 409)
            self.grant = agent_progress.approval(label, cwd, timeout)
            if self.grant not in ("once", "task"):
                agent_progress.note("已跳过命令执行")
                raise DesktopError(
                    "本轮未获授权或确认超时，请保留草稿并说明未验证。", 403
                )
        timeout = min(60, agent_model.remaining_seconds() - 15)
        if timeout <= 0:
            raise DesktopError("剩余时间不足，已跳过验证。", 409)
        agent_progress.note("正在临时副本执行 · " + label[:140])
        record = {"command": label, "directory": cwd, "files": list(self.drafts)}
        self.commands.append(record)
        try:
            result = agent_sandbox.run(
                self.root, self.paths, self.drafts, self.files, cwd, argv, timeout
            )
        except DesktopError as exc:
            record.update(
                ok=False, exit=None, timeout=False, error=str(exc), seconds=0, omitted=0
            )
            self.last_tested = None
            raise
        record.update({k: v for k, v in result.items() if k != "output"})
        self.last_tested = self.drafts.copy()
        agent_progress.note(
            "命令执行超时"
            if result["timeout"]
            else f"命令退出码 {result['exit']} · {label[:100]}"
        )
        return result

    def merge(self, edits):
        # A legacy final-only edit never inherits a green check from another draft.
        direct = {item["path"] for item in edits}
        return [
            *edits,
            *[
                {
                    "path": path,
                    "operation": "delete"
                    if value is None
                    else "edit"
                    if path in self.files
                    else "create",
                    "content": value or "",
                }
                for path, value in self.drafts.items()
                if path not in direct
            ],
        ]

    def report(self, final):
        return {
            "plan": self.steps,
            "lookups": self.lookups,
            "commands": self.commands,
            "sandbox": self.sandbox,
            "declined": self.grant == "deny",
            "current": self.last_tested is not None and self.last_tested == final,
        }
