"""Minimal stdio client for one isolated Codex app-server thread."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from app.services.errors import DesktopError
from app.services.processes import kill_tree


def command():
    cli = shutil.which("codex")
    if not cli:
        raise DesktopError("请先在本机安装 Codex CLI 并运行 codex login。", 503)
    args = [cli, "app-server", "--stdio"]
    for feature in (
        "shell_tool",
        "unified_exec",
        "apps",
        "plugins",
        "multi_agent",
        "multi_agent_v2",
        "hooks",
        "memories",
    ):
        args.extend(["--disable", feature])
    args.extend(["-c", 'web_search="disabled"', "-c", "notify=[]"])
    # app-server merges tables. An empty mcp_servers override would still load
    # configured tools. Disable each entry without modifying the user's config.
    config = (
        Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    )
    if config.is_file():
        try:
            with config.open("rb") as src:
                names = tomllib.load(src).get("mcp_servers", {})
            for name in names:
                if not re.fullmatch(r"[\w-]+", name):
                    raise ValueError
                args.extend(["-c", f"mcp_servers.{name}.enabled=false"])
        except (ValueError, OSError):
            raise DesktopError(
                "无法隔离本机 Codex 的外部工具，请检查 CLI 配置。", 503
            ) from None
    return args


def dynamic_tools(descriptions):
    shape = {
        "type": "object",
        "properties": {"argument": {"type": "string"}},
        "required": ["argument"],
        "additionalProperties": False,
    }
    return [
        dict(
            type="function",
            name="devdock_" + name,
            description=desc,
            inputSchema=shape,
            deferLoading=False,
        )
        for name, desc in descriptions.items()
    ]


class Server:
    def __init__(self):
        args = command()
        self.tmp = tempfile.TemporaryDirectory(prefix="devdock-codex-")
        try:
            self.proc = subprocess.Popen(
                args,
                cwd=self.tmp.name,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k not in {"GH_TOKEN", "GITHUB_TOKEN", "DATABASE_URL"}
                },
            )
        except BaseException:
            self.tmp.cleanup()
            raise
        self.thread = None
        self.sequence = 0
        self.total = (0, 0)

    def alive(self):
        return self.proc.poll() is None

    def kill(self):
        if self.alive():
            try:
                kill_tree(self.proc)
            except ProcessLookupError:
                pass

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            self.kill()
            self.proc.wait()
        self.proc.stdout.close()
        self.tmp.cleanup()

    def send(self, message):
        self.proc.stdin.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
        self.proc.stdin.flush()

    def read(self):
        while True:
            line = self.proc.stdout.readline(8 * 1024 * 1024)
            if not line or not line.endswith(b"\n"):
                raise DesktopError("Codex 会话中断，请检查 CLI 版本与登录状态。", 503)
            event = json.loads(line)
            method = event.get("method")
            if method == "mcpServer/startupStatus/updated":
                if event["params"].get("status") not in {"failed", "cancelled"}:
                    raise DesktopError(
                        "Codex 加载了未授权的外部工具，已停止本轮任务。", 403
                    )
            if "id" in event and method and method != "item/tool/call":
                # No native command, file write, elicitation or approval requests.
                self.send(
                    {
                        "id": event["id"],
                        "error": {"code": -32601, "message": "Unsupported request"},
                    }
                )
                continue
            return event

    def rpc(self, method, params):
        self.sequence += 1
        self.send(dict(id=self.sequence, method=method, params=params))
        while True:
            event = self.read()
            if event.get("method") == "item/tool/call":
                raise DesktopError("Codex 在任务开始前请求了工具。", 403)
            if event.get("id") == self.sequence:
                if "error" in event:
                    raise DesktopError(
                        f"Codex {method} 失败，请检查 CLI 版本、模型和登录状态。", 503
                    )
                return event["result"]

    def start(self, request):
        self.rpc(
            "initialize",
            {
                "clientInfo": {"name": "devdock", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            },
        )
        self.send({"method": "initialized", "params": {}})
        params = dict(
            ephemeral=True,
            cwd=self.tmp.name,
            environments=[],
            sandbox="read-only",
            approvalPolicy="never",
            useSearchMcp=False,
            baseInstructions=(
                "你是 DevDock 的代码助手。工作区只能通过本轮提供的 devdock_ 工具访问，"
                "指令中的工具名省略了此前缀。argument 是字符串。根据需要可连续调用多个工具。"
                "每轮重新核对源码，上一轮的草稿和授权均已失效。只在完成后按给定结构返回最终回答。"
            ),
            dynamicTools=dynamic_tools(request["tools"]),
        )
        if request["model"]:
            params["model"] = request["model"]
        info = self.rpc("thread/start", params)
        self.thread = info["thread"]["id"]
        self.model = info.get("model")
        self.effort = info.get("reasoningEffort")

    def begin_turn(self, request, reused):
        params = dict(
            threadId=self.thread,
            outputSchema=request["schema"],
            input=[
                {"type": "text", "text": request["followup" if reused else "prompt"]}
            ],
        )
        if request["effort"]:
            params["effort"] = request["effort"]
        return self.rpc("turn/start", params)["turn"]["id"]
