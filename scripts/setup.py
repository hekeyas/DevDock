"""Local installation and lifecycle commands for DevDock. Standard library only."""

import argparse
import http.client
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local"
PID = STATE / "setup.pid"
SERVER = ["bash", str(ROOT / "scripts/dev.sh")]
WEB = "http://127.0.0.1:3100"
HEALTH = "/api/v1/health"
LOGS = "请查看 .local/ 下的 setup.log、api.log、web.log 和 checkouts.log。"


def inspect_environment():
    """Check the local install path without installing packages or touching the database."""
    problems = []
    if sys.version_info < (3, 9):
        problems.append("安装助手需要 Python 3.9 或更高版本。")
    if platform.system() not in ("Darwin", "Linux") or os.geteuid() == 0:
        problems.append("请在 macOS 或 Linux 上以普通用户运行。")
    tools = ("git", "make", "bash", "lsof", "curl", "tar", "uv", "node", "pnpm", "ps")
    missing = [tool for tool in tools if not shutil.which(tool)]
    if missing:
        problems.append("缺少命令或不在 PATH 中：" + "、".join(missing))
    if "node" not in missing:
        node = subprocess.run(["node", "-v"], capture_output=True, text=True)
        match = re.match(r"v(\d+)\.", node.stdout)
        if not match or int(match[1]) < 22:
            problems.append("请切换到 Node.js 22 或更高版本。")
    editor = os.getenv("DEVDOCK_CODE_SERVER")
    if editor and not (os.path.isabs(editor) and shutil.which(editor)):
        problems.append("DEVDOCK_CODE_SERVER 需要指向可执行文件的绝对路径。")
    if os.getenv("DATABASE_URL"):
        problems.append(
            "检测到 DATABASE_URL。使用本地库请运行 env -u DATABASE_URL make setup。使用专用外部库请先阅读 INSTALL.md。"
        )
    elif "bash" not in missing:
        check = subprocess.run(
            ["bash", "scripts/db.sh", "check"], capture_output=True, text=True
        )
        if check.returncode:
            problems.append(check.stdout.strip() or "检查本地 PostgreSQL 工具失败。")
        else:
            print(check.stdout.strip(), flush=True)
        limit = 103 if platform.system() == "Darwin" else 107
        if len(os.fsencode(STATE / "socket/.s.PGSQL.5442")) > limit:
            problems.append("本地数据库套接字路径过长，请在较短的目录安装。")
    # A non-root lsof can miss a listener owned by a different user.
    for port in (3100, 8100):
        try:
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("127.0.0.1", port))
        except OSError as exc:
            problems.append(
                f"端口 {port} 不可用（{exc.strerror}）。已有 DevDock 可用 make verify 验收。"
            )
    return problems


def doctor():
    problems = inspect_environment()
    if problems:
        raise SystemExit("\n".join(f"× {p}" for p in problems))
    print(
        "本地环境检查通过。后端 Python 由 uv 管理，前端使用仓库锁定的 pnpm。",
        flush=True,
    )


def probe(port, path):
    # Do not use system proxies or follow redirects when checking loopback services.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200:
            return False
        body = response.read(512 * 1024)
        if path == HEALTH:
            return json.loads(body) == {"status": "ready"}
        return b"<title>DevDock" in body
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def verify(process=None, timeout=120):
    checks = [
        (8100, HEALTH, "API 与数据库"),
        (3100, "/", "工作台"),
        (3100, HEALTH, "前端代理"),
    ]
    deadline = time.monotonic() + timeout
    while True:
        if process and process.poll() is not None:
            raise SystemExit("启动进程提前退出。" + LOGS)
        failed = next(
            (name for port, path, name in checks if not probe(port, path)), None
        )
        if not failed:
            print(f"工作台、API、数据库和前端代理已就绪。打开 {WEB}")
            return
        if not process or time.monotonic() >= deadline:
            raise SystemExit(f"{failed}未就绪。" + LOGS)
        time.sleep(1)


def managed_pid():
    """A stale PID alone must never authorize stopping another service."""
    try:
        pid = int(PID.read_text().strip())
    except (FileNotFoundError, ValueError):
        return None
    if pid > 1:
        ps = subprocess.run(
            ["ps", "-ww", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
        )
        if ps.returncode == 0 and ps.stdout.strip() == " ".join(SERVER):
            return pid
    return None


def setup():
    if managed_pid():
        print("已从当前目录启动，复用现有工作台。运行 make stop 可停止。")
        verify()
        return
    doctor()
    subprocess.run(["make", "install"], check=True)
    print("正在启动本地服务，等待工作台通过验收…", flush=True)
    with (STATE / "setup.log").open("a") as log:
        server = subprocess.Popen(
            SERVER,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        PID.write_text(str(server.pid))
        verify(server)
    except BaseException:
        if server.poll() is None:
            server.terminate()
            server.wait(timeout=30)
        PID.unlink(missing_ok=True)
        raise
    print("在本目录运行 make stop 停止，数据会保留。")


def stop():
    pid = managed_pid()
    if pid is None:
        print("未找到本目录由 make setup 启动的服务。make dev 请在原终端按 Ctrl+C。")
        return
    os.kill(pid, signal.SIGTERM)
    for _ in range(100):
        if managed_pid() != pid:
            PID.unlink(missing_ok=True)
            print("DevDock 已停止，本地数据已保留。")
            return
        time.sleep(0.25)
    raise SystemExit("服务仍在退出中，请稍后再检查。" + LOGS)


def main():
    actions = {"doctor": doctor, "setup": setup, "verify": verify, "stop": stop}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=actions)
    action = parser.parse_args().action
    os.chdir(ROOT)
    if sys.platform == "win32":
        if __package__:
            from . import windows
        else:
            import windows

        windows.run(action, verify)
        return
    import fcntl

    if action in ("doctor", "verify"):
        actions[action]()
        return
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / "setup.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("安装或停止操作仍在进行中，请稍候。") from None
        actions[action]()


if __name__ == "__main__":
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if stream and not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, subprocess.SubprocessError) as error:
        sys.exit(f"操作未完成：{error}。请参阅 INSTALL.md。")
