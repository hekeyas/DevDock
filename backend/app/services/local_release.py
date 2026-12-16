"""User-confirmed foreground HTTP apps in temporary worktree copies.

This is normal local process execution, not a sandbox. Only trusted checkouts
should be run. No model or browser supplies commands to the start endpoint.
"""

import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from threading import Event, Lock, Thread

from app.services.agent_files import open_source
from app.services.deployment import STALE, Workspace, redact
from app.services.errors import DesktopError
from app.services.processes import kill_tree

# The user must review the full argv, including package scripts. Hosts outside
# this set, shell recipes and system administration remain instructions only.
HOSTS = frozenset(
    "npm pnpm yarn bun node python python3 uv uvicorn gunicorn go cargo java mvn gradle "
    "dotnet ruby bundle php composer deno flask streamlit vite".split()
)
RESERVED = re.compile(
    r"(?i)^(PATH|SHELL|HOME|USER|.*_PROXY|TMPDIR|LANG|LD_.*|DYLD_.*|PYTHON.*|NODE_.*|NPM_.*|GIT_.*|BASH_.*|ENV|JAVA_TOOL_OPTIONS|_JAVA_OPTIONS|GODEBUG|GOPATH|SYSTEMROOT|WINDIR|PATHEXT|COMSPEC|USERPROFILE|TEMP|TMP|APPDATA|LOCALAPPDATA)$"
)
PREPARE_TIMEOUT = 600
READY_TIMEOUT = 90
LOG_LIMIT = 12000
MAX_BYTES = 300 * 1024 * 1024
_lock = Lock()
_runs = {}
_tickets = {}


def command_prefix(name):
    if name not in HOSTS:
        return None
    if os.name == "nt" and name == "python3":
        name = "python"
    program = shutil.which(name)
    if not program or not Path(program).is_absolute():
        return None
    if os.name != "nt" or Path(program).suffix.lower() == ".exe":
        return [program]
    # Pass reviewed arguments directly to Node instead of a .cmd shell wrapper.
    js = {
        "npm": "npm/bin/npm-cli.js",
        "pnpm": "pnpm/bin/pnpm.cjs",
        "yarn": "yarn/bin/yarn.js",
    }.get(name)
    if js and (node := shutil.which("node.exe")):
        script = Path(program).parent / "node_modules" / js
        if Path(node).is_absolute() and script.is_file():
            return [node, str(script)]
    return None


def artifact(name):
    if os.name == "nt" and not name.lower().endswith(".exe"):
        return False
    return bool(re.fullmatch(r"\./[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}", name))


def valid_command(argv):
    return (
        0 < len(argv) <= 48
        and (argv[0] in HOSTS or artifact(argv[0]))
        and all(
            0 < len(arg) <= 512
            and not re.search(
                r"[\x00-\x1f\x7f]|[;&|<>]|0\.0\.0\.0|\[::\]|^\.\./|^/|^~|^\.\.$", arg
            )
            for arg in argv
        )
        and not any(
            arg
            in {
                "-c",
                "-e",
                "--eval",
                "--exec",
                "--global",
                "-g",
                "--daemon",
                "--detach",
                "--system",
                "--user",
            }
            for arg in argv
        )
    )


def address(target):
    port = target["port"]
    path = target["health_path"]
    if not re.fullmatch(r"[0-9]{4,5}", port) or not 1024 <= int(port) <= 65535:
        return None
    if (
        not re.fullmatch(r"/[A-Za-z0-9._~/-]{0,255}", path)
        or "//" in path
        or ".." in path
    ):
        return None
    return f"http://127.0.0.1:{port}{path}"


def port_free(port):
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", int(port)))
            return True
        except OSError:
            return False


def preflight(workspace, target):
    checks = []

    def check(label, ok, detail):
        checks.append(dict(label=label, ok=bool(ok), detail=detail))

    steps = target["steps"]
    phases = [s["phase"] for s in steps]
    valid = (
        bool(steps)
        and len(steps) <= 12
        and phases[-1] == "start"
        and all(phase in {"install", "build"} for phase in phases[:-1])
    )
    check(
        "本机运行方式",
        target["mode"] == "local" and valid,
        "仅自动托管单个前台 HTTP 服务",
    )
    check(
        "源码副本",
        bool(workspace.files)
        and workspace.size <= MAX_BYTES
        and len(workspace.files) <= 30000,
        f"{len(workspace.files)} 个文件，{workspace.size / 1048576:.1f} MB，限 300 MB",
    )
    check(
        "命令与依据",
        valid and all(s["source"] and valid_command(s["argv"]) for s in steps),
        "逐步核对程序和参数，不接收 Shell 命令或系统安装操作",
    )
    # A loopback probe alone cannot prove which interface the program uses.
    # Require the launch plan to also name a local binding or cite it.
    launch = steps[-1]["argv"] if steps else []
    bindings = [*launch, *(ref["text"] for ref in target["evidence"])]
    check(
        "监听地址",
        any(
            re.search(r"(?<![\w.])(?:127\.0\.0\.1|localhost)(?![\w.])", line)
            for line in bindings
        ),
        "请核实程序仅监听本机，若缺少依据请让 AI 补查绑定地址",
    )
    directories = {s["directory"] for s in steps}

    def exists(directory):
        if directory == ".":
            return True
        return bool(directory) and any(
            p.startswith(directory + "/") for p in workspace.files
        )

    check(
        "工作目录", all(exists(d) for d in directories), "、".join(sorted(directories))
    )
    for name in sorted({step["argv"][0] for step in steps if step["argv"]}):
        if artifact(name):
            output = Path(steps[-1]["directory"]) / name
            generated = (
                "build" in phases
                and steps[-1]["argv"]
                and steps[-1]["argv"][0] == name
                and not any(s["argv"] and s["argv"][0] == name for s in steps[:-1])
                and output.as_posix() not in workspace.files
            )
            check(
                name,
                generated,
                "启动前将检查构建产物" if generated else "仅支持本次新构建的程序",
            )
            continue
        prefix = command_prefix(name)
        check(
            name,
            prefix,
            " ".join(prefix)
            if prefix
            else ("未找到可直接运行的程序" if name in HOSTS else "需要人工操作"),
        )
    url = address(target)
    available = url and port_free(target["port"])
    check(
        "本机端口",
        available,
        (url if available else "端口被占用或无法绑定，请换一个端口")
        if url
        else "需要明确的非特权端口和 HTTP 验收路径",
    )
    check(
        "待确认事项",
        not target["missing"],
        "；".join(target["missing"]) or "模型未发现缺失项，请核对运行时版本及外部依赖",
    )
    if target["variables"]:
        check(
            "运行配置",
            len(target["variables"]) <= 24
            and not any(RESERVED.fullmatch(v) for v in target["variables"]),
            "仅接收应用变量，不能覆盖执行环境",
        )
    return checks


def override(target, port):
    if not port or port == target["port"]:
        return target
    if (
        not address(target)
        or not target["steps"]
        or not address({**target, "port": port})
    ):
        raise DesktopError("请输入 1024 到 65535 的端口。", 422)
    step = target["steps"][-1]
    prefixes = ("", "127.0.0.1:", "localhost:", "--port=", "--listen=127.0.0.1:")
    substitutions = {prefix + target["port"]: prefix + port for prefix in prefixes}
    argv = [substitutions.get(arg, arg) for arg in step["argv"]]
    if argv == step["argv"] or step["phase"] != "start":
        raise DesktopError("启动参数中没有可替换的端口，请补充要求后重新识别。", 422)
    return {
        **target,
        "port": port,
        "steps": [*target["steps"][:-1], {**step, "argv": argv}],
    }


def review(repo_id, workspace, plan, index, port=""):
    target = override(choose(workspace, plan, index), port)
    checks = preflight(workspace, target)
    ticket = None
    with _lock:
        _tickets.pop(repo_id, None)
    if all(row["ok"] for row in checks):
        ticket = secrets.token_hex(20)
        with _lock:
            _tickets[repo_id] = (
                ticket,
                plan["id"],
                index,
                signature(target, checks),
                time.monotonic() + 300,
            )
    return dict(
        checks=checks, ticket=ticket, url=address(target), steps=target["steps"]
    )


def signature(target, checks):
    return hashlib.sha256(
        json.dumps([target, checks], sort_keys=True).encode()
    ).digest()


def choose(workspace, plan, index):
    workspace.check(plan["version"])
    if index < 0 or index >= len(plan["targets"]):
        raise DesktopError(STALE, 409)
    return plan["targets"][index]


def start(repo_id, workspace, plan, index, ticket, values, port=""):
    target = override(choose(workspace, plan, index), port)
    if set(values) != set(target["variables"]) or any(
        not v or len(v) > 4096 or "\x00" in v for v in values.values()
    ):
        raise DesktopError("请补齐本方案所需的运行配置。", 422)
    checks = preflight(workspace, target)
    with _lock:
        record = _tickets.get(repo_id)
        if (
            not record
            or record[0] != ticket
            or record[1:4] != (plan["id"], index, signature(target, checks))
            or record[4] < time.monotonic()
            or not all(c["ok"] for c in checks)
        ):
            raise DesktopError("确认已过期或环境发生变化，请重新检查。", 409)
        previous = _runs.get(repo_id)
        if previous and previous.thread.is_alive():
            raise DesktopError("本仓库已有任务运行中，请先停止。", 409)
        del _tickets[repo_id]
        run = Release(workspace, target, values)
        _runs[repo_id] = run
        run.thread.start()
        return run.view()


def status(repo_id):
    with _lock:
        run = _runs.get(repo_id)
    return run.view() if run else None


def stop(repo_id, run_id):
    with _lock:
        run = _runs.get(repo_id)
        if not run or run.id != run_id:
            raise DesktopError("本次部署已结束，请刷新状态。", 409)
        run.cancel.set()
    return run.view()


def close_all():
    with _lock:
        active = list(_runs.values())
        _tickets.clear()
        _runs.clear()
    for run in active:
        run.cancel.set()
    for run in active:
        run.thread.join(4)


def probe(target):
    connection = http.client.HTTPConnection("127.0.0.1", int(target["port"]), timeout=1)
    try:
        connection.request("GET", target["health_path"])
        return connection.getresponse().status
    except (OSError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def copy_sources(workspace, destination, cancel):
    for path, expected in workspace.files.items():
        if cancel.is_set():
            return
        source = workspace.root / path
        if source.resolve() != source:
            raise DesktopError(STALE, 409)
        fd = open_source(source)
        with os.fdopen(fd, "rb") as src:
            st = os.fstat(fd)
            if (
                st.st_dev,
                st.st_ino,
                st.st_size,
                st.st_mtime_ns,
                st.st_ctime_ns,
            ) != expected:
                raise DesktopError(STALE, 409)
            out = destination / path
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            out.chmod(0o700 if st.st_mode & 0o111 else 0o600)
    Workspace(workspace.root).check(workspace.version)


def terminate(process):
    if os.name == "nt":
        if process.poll() is None:
            kill_tree(process)
        process.wait()
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            pass
        kill_tree(process)
    except ProcessLookupError:
        pass
    process.wait()


class Release:
    def __init__(self, workspace, target, values):
        self.id = secrets.token_hex(16)
        self.lock = Lock()
        self.cancel = Event()
        self.data = dict(
            id=self.id,
            name=target["name"],
            version=workspace.version,
            state="copy",
            step=-1,
            message="正在准备运行副本",
            log="",
            url=None,
            code=None,
            steps=[step["title"] for step in target["steps"]],
        )
        self.thread = Thread(
            target=self._run, args=(workspace, target, values), daemon=True
        )

    def update(self, **data):
        with self.lock:
            self.data.update(data)

    def view(self):
        with self.lock:
            return dict(self.data)

    def log(self, line):
        with self.lock:
            self.data["log"] = (self.data["log"] + line)[-LOG_LIMIT:]

    def _drain(self, pipe, values):
        with pipe:
            for chunk in iter(lambda: pipe.readline(16384), b""):
                line = chunk.decode("utf-8", "replace")
                for value in values.values():
                    line = line.replace(value, "[已隐藏]")
                self.log(redact(re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line)))

    def _step(self, folder, env, index, step, target, values):
        phase = step["phase"]
        launch = phase == "start"
        self.update(state=phase, step=index, message=step["title"])
        self.log(f"\n› {step['title']}\n")
        if launch and not port_free(target["port"]):
            raise DesktopError("端口已被占用，启动已取消。", 409)
        argv = step["argv"]
        prefix = command_prefix(argv[0])
        cwd = folder / step["directory"]
        if launch and artifact(argv[0]):
            output = cwd / argv[0]
            if (
                output.resolve() == output
                and output.is_file()
                and os.access(output, os.X_OK)
            ):
                prefix = [str(output)]
        if not prefix or cwd.resolve() != cwd or not cwd.is_dir():
            raise DesktopError("执行环境已变化，请重新检查。", 409)
        child = subprocess.Popen(
            [*prefix, *argv[1:]],
            cwd=cwd,
            env={**env, **(values if launch else {})},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        drain = Thread(target=self._drain, args=(child.stdout, values), daemon=True)
        drain.start()
        try:
            deadline = time.monotonic() + (READY_TIMEOUT if launch else PREPARE_TIMEOUT)
            ready = False
            failures = 0
            while not self.cancel.is_set():
                code = child.poll()
                if code is not None:
                    if code or launch:
                        raise DesktopError(
                            f"{step['title']} 已退出，退出码 {code}。请检查日志。", 422
                        )
                    return
                if not ready and time.monotonic() > deadline:
                    raise DesktopError(
                        "等待 HTTP 验收超时。" if launch else "安装或构建超时。", 504
                    )
                if launch:
                    code = probe(target)
                    if code is not None and 200 <= code < 300 and child.poll() is None:
                        failures = 0
                        self.update(
                            state="running",
                            url=address(target),
                            message="服务已启动，HTTP 验收通过",
                            code=code,
                        )
                        ready = True
                    elif ready:
                        failures += 1
                        if failures >= 3:
                            self.update(
                                state="unhealthy",
                                message="连续三次验收失败，请查看日志或停止服务。",
                                code=code,
                            )
                    else:
                        self.update(
                            state="verify", message="正在等待服务响应", code=code
                        )
                self.cancel.wait(5 if ready else 0.4)
        finally:
            terminate(child)
            drain.join(1)

    def _run(self, workspace, target, values):
        try:
            with tempfile.TemporaryDirectory(prefix="devdock-release-") as tmp:
                home = Path(tmp).resolve()
                folder = home / "app"
                folder.mkdir()
                copy_sources(workspace, folder, self.cancel)
                env = dict(
                    PATH=os.environ.get("PATH", os.defpath),
                    HOME=str(home),
                    TMPDIR=str(home),
                    LANG="en_US.UTF-8",
                    PYTHONUNBUFFERED="1",
                    NO_COLOR="1",
                )
                if os.name == "nt":
                    env.update(
                        SYSTEMROOT=os.environ["SystemRoot"],
                        USERPROFILE=str(home),
                        TEMP=str(home),
                        TMP=str(home),
                        PYTHONUTF8="1",
                        APPDATA=str(home / "AppData/Roaming"),
                        LOCALAPPDATA=str(home / "AppData/Local"),
                        COMSPEC=os.environ["COMSPEC"],
                        PATHEXT=os.environ["PATHEXT"],
                    )
                # A private HOME must not force an already installed toolchain
                # to be downloaded again. Pass cache directories only.
                caches = {
                    "GOMODCACHE": Path.home() / "go/pkg/mod",
                    "PIP_CACHE_DIR": Path.home() / ".cache/pip",
                    "UV_CACHE_DIR": Path.home() / ".cache/uv",
                    "npm_config_cache": Path.home() / ".npm",
                }
                for name, fallback in caches.items():
                    path = Path(os.environ.get(name) or fallback)
                    if path.is_absolute() and path.is_dir():
                        env[name] = str(path)
                for i, step in enumerate(target["steps"]):
                    if self.cancel.is_set():
                        break
                    self._step(folder, env, i, step, target, values)
            self.update(
                state="stopped", message="已停止并清理运行副本", url=None, code=None
            )
        except DesktopError as exc:
            self.update(state="failed", message=str(exc), url=None)
        except (OSError, RuntimeError, ValueError):
            self.update(
                state="failed",
                message="启动进程或准备运行副本失败，请检查目录、空间和运行环境。",
                url=None,
            )
