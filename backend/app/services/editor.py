"""Manage the single local IDE for a running DevDock API."""

import json
import os
import select
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from urllib.parse import quote, urlencode

from app.services.github import DesktopError
from app.services.local_git import PROJECT
from app.services.local_tools import code_server_executable


@dataclass(frozen=True)
class EditorConnection:
    port: int
    prefix: str
    token: str = field(repr=False)

    def workspace_url(
        self, host: str, directory: Path, file: Path | None = None
    ) -> str:
        query = {"folder": str(directory)}
        if file is not None:
            # The bundled workbench uses "remote" for its Unix-socket extension host.
            uri = "vscode-remote://remote" + quote(str(file), safe="/")
            query["payload"] = json.dumps([["openFile", uri]])
        return f"http://{host}:{self.port}{self.prefix}?" + urlencode(query)


class EditorRuntime:
    def __init__(self):
        self.lock = Lock()
        self.process: subprocess.Popen | None = None
        self.connection: EditorConnection | None = None

    def open(self) -> EditorConnection:
        with self.lock:
            if self.process and self.process.poll() is None and self.connection:
                return self.connection
            self._close()
            binary = code_server_executable()
            if not binary:
                raise DesktopError(
                    "本地编辑器尚未安装。请在 DevDock 项目目录运行 make install-editor。",
                    503,
                )
            node = shutil.which("node")
            if not node:
                raise DesktopError(
                    "未找到 Node.js，请安装项目所需的 Node.js 后重试。", 503
                )

            state = (
                Path(
                    os.environ.get("DEVDOCK_EDITOR_STATE_DIR")
                    or PROJECT / ".local/editor"
                )
                .expanduser()
                .resolve()
            )
            gateway = PROJECT / "frontend/server/editor-gateway.cjs"
            try:
                state.mkdir(mode=0o700, parents=True, exist_ok=True)
                with (state / "runtime.log").open("ab") as log:
                    process = subprocess.Popen(
                        [node, str(gateway), binary, str(state)],
                        cwd=PROJECT,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=log,
                        start_new_session=True,
                    )
                self.process = process
                if not select.select([process.stdout], [], [], 23)[0]:
                    raise TimeoutError("No startup response")
                ready = json.loads(process.stdout.readline(1024))
                self.connection = EditorConnection(**ready)
                return self.connection
            except (OSError, ValueError, TypeError) as exc:
                self._close()
                raise DesktopError(
                    f"本地编辑器启动失败。请重试，或查看 {state / 'runtime.log'}。", 503
                ) from exc

    def _close(self):
        process, self.process, self.connection = self.process, None, None
        if process is None:
            return
        # EOF allows the gateway to stop code-server and its terminal processes.
        process.stdin.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()

    def close(self):
        with self.lock:
            self._close()


editor = EditorRuntime()
