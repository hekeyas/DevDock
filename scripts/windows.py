"""Windows backend for scripts/setup.py. Requires only the Python standard library."""

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local"
DATA = STATE / "postgres-win"
PASSWORD = STATE / "postgres-win.key"
STOP = STATE / "windows.stop"
FRONTEND = ROOT / "frontend"
BACKEND = ROOT / "backend"
PYTHON = BACKEND / ".venv/Scripts/python.exe"
PORT = 5442


def create_state():
    try:
        STATE.mkdir(mode=0o700)
    except FileExistsError:
        if not STATE.is_dir():
            raise
        return

    # An elevated shell may create files owned by Administrators. PostgreSQL
    # drops that group, so give the creating user access by SID on this new
    # directory only, before creating the password or starting initdb.
    system = Path(os.environ["SystemRoot"]) / "System32"
    user = subprocess.check_output(
        [system / "whoami.exe", "/user", "/fo", "csv", "/nh"]
    )
    match = re.search(rb'"(S-1-(?:[0-9]+-)+[0-9]+)"\s*$', user)
    if not match:
        raise SystemExit("无法识别当前 Windows 用户，请检查 whoami /user。")
    sid = match[1].decode("ascii")
    subprocess.run(
        [system / "icacls.exe", STATE, "/grant", f"*{sid}:(OI)(CI)M", "/q"],
        check=True,
        stdout=subprocess.DEVNULL,
    )


@contextmanager
def lock(name):
    """The OS releases the byte lock on exit, even after a crash."""
    import msvcrt

    with (STATE / name).open("a+b") as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except PermissionError:
            yield False
        else:
            yield True


def running():
    with lock("windows.run.lock") as acquired:
        return not acquired


def postgres_bin():
    version_file = DATA / "PG_VERSION"
    versions = (
        [version_file.read_text().strip()] if version_file.exists() else ["16", "17"]
    )
    if versions[0] not in ("16", "17"):
        raise SystemExit("本地数据库版本不受支持，请核对 .local/postgres-win。")
    paths = []
    if pg := shutil.which("pg_ctl.exe"):
        paths.append(Path(pg).parent)
    if pg_bin := os.environ.get("PGBIN"):
        paths.append(Path(pg_bin))
    base = Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "PostgreSQL"
    paths.extend(base / v / "bin" for v in versions)
    for folder in paths:
        if not all(
            (folder / (tool + ".exe")).is_file()
            for tool in ("initdb", "pg_ctl", "postgres")
        ):
            continue
        version = subprocess.check_output([folder / "pg_ctl.exe", "--version"])
        if any(f" {v}.".encode() in version for v in versions):
            return folder
    raise SystemExit(
        f"请安装 PostgreSQL {' 或 '.join(versions)}，并将其 bin 目录加入 PATH。"
    )


def doctor():
    if sys.version_info < (3, 9):
        raise SystemExit("安装助手需要 Python 3.9 或更新版本。")
    if os.getenv("DATABASE_URL"):
        raise SystemExit(
            "检测到 DATABASE_URL。请在未设置该变量的终端中使用 Windows 本地安装。"
        )
    missing = [tool for tool in ("git", "uv", "node", "pnpm") if not shutil.which(tool)]
    if missing:
        raise SystemExit("缺少命令或不在 PATH 中：" + "、".join(missing))
    node = subprocess.check_output(["node", "--version"]).strip()
    if int(node.lstrip(b"v").split(b".")[0]) < 22:
        raise SystemExit("请安装 Node.js 22 或更新版本。")
    package = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))
    pnpm = shutil.which("pnpm")
    version = (
        subprocess.check_output([pnpm, "--version"], cwd=FRONTEND).decode().strip()
    )
    if "pnpm@" + version != package["packageManager"]:
        raise SystemExit("请使用 " + package["packageManager"] + "。")
    postgres_bin()
    for port in (3100, 8100, PORT):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                raise SystemExit(f"端口 {port} 不可用，请先检查端口占用。") from None
    print("Windows 本地环境检查通过。", flush=True)


@contextmanager
def database():
    """Keep this checkout separate from Windows services and the Unix cluster."""
    pg = postgres_bin()
    first_run = not (DATA / "PG_VERSION").exists()
    if first_run:
        if DATA.exists() and any(DATA.iterdir()):
            raise SystemExit("本地数据库目录不为空且缺少 PG_VERSION，请先检查数据。")
        if not PASSWORD.exists():
            with PASSWORD.open("x", encoding="ascii") as key:
                key.write(secrets.token_hex(32))
    if not PASSWORD.is_file() or not PASSWORD.stat().st_size:
        raise SystemExit("缺少本地数据库密钥，请从备份恢复 .local/postgres-win.key。")
    if first_run:
        subprocess.run(
            [
                pg / "initdb.exe",
                "-D",
                DATA,
                "-U",
                "devflow",
                "--locale=C",
                "-E",
                "UTF8",
                "-A",
                "scram-sha-256",
                f"--pwfile={PASSWORD}",
            ],
            check=True,
        )
    ctl = [pg / "pg_ctl.exe", "-D", DATA, "-w"]
    subprocess.run(
        [
            *ctl,
            "-l",
            STATE / "postgres-win.log",
            "-o",
            f"-h 127.0.0.1 -p {PORT}",
            "start",
        ],
        check=True,
    )
    try:
        yield
    finally:
        subprocess.run([*ctl, "-m", "fast", "stop"], check=True)


def end_tree(process):
    # No saved PID or port lookup: only stop a live child of this supervisor.
    if process.poll() is None:
        result = subprocess.run(
            [
                Path(os.environ["SystemRoot"]) / "System32/taskkill.exe",
                "/PID",
                str(process.pid),
                "/T",
                "/F",
            ],
            stdout=subprocess.DEVNULL,
        )
        if result.returncode and process.poll() is None:
            raise SystemExit("服务停止失败，请查看 .local/setup.log。")
        process.wait(timeout=15)


def supervise():
    with lock("windows.run.lock") as acquired:
        if not acquired:
            raise SystemExit("本目录已有工作台在运行。")
        with database(), ExitStack() as cleanup:
            subprocess.run(
                [PYTHON, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True
            )
            children = []
            for name, cwd, argv in (
                (
                    "api",
                    BACKEND,
                    [
                        PYTHON,
                        "-m",
                        "uvicorn",
                        "app.main:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "8100",
                    ],
                ),
                ("checkouts", BACKEND, [PYTHON, "-m", "app.jobs.checkouts"]),
                (
                    "web",
                    FRONTEND,
                    [
                        "node",
                        "node_modules/next/dist/bin/next",
                        "dev",
                        "--webpack",
                        "--hostname",
                        "127.0.0.1",
                        "--port",
                        "3100",
                    ],
                ),
            ):
                if STOP.exists():
                    return
                with (STATE / (name + ".log")).open("ab") as log:
                    child = subprocess.Popen(
                        argv,
                        cwd=cwd,
                        stdin=subprocess.DEVNULL,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                cleanup.callback(end_tree, child)
                children.append((name, child))
            while not STOP.exists():
                for name, child in children:
                    if child.poll() is not None:
                        raise SystemExit(f"{name} 已退出，请查看 .local/{name}.log。")
                time.sleep(0.25)
        STOP.unlink(missing_ok=True)


def stop():
    if not running():
        print("本目录没有正在运行的工作台。")
        return
    STOP.touch()
    for _ in range(240):
        if not running():
            if STOP.exists():
                raise SystemExit(
                    "后台进程已退出，无法确认服务都已停止，请查看 .local/setup.log。"
                )
            print("DevDock 已停止，数据已保留。")
            return
        time.sleep(0.25)
    raise SystemExit("仍在停止，请查看 .local/setup.log。")


def setup(verify):
    if running():
        verify()
        return
    doctor()
    subprocess.run(["uv", "sync", "--locked"], cwd=BACKEND, check=True)
    subprocess.run(
        [shutil.which("pnpm"), "install", "--frozen-lockfile"], cwd=FRONTEND, check=True
    )
    STOP.unlink(missing_ok=True)
    print("正在启动工作台…", flush=True)
    with (STATE / "setup.log").open("ab") as log:
        server = subprocess.Popen(
            [sys.executable, "-X", "utf8", str(Path(__file__).resolve())],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW
            | subprocess.CREATE_NEW_PROCESS_GROUP,
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"},
        )
    try:
        verify(server, timeout=180)
    except BaseException:
        STOP.touch()
        server.wait(timeout=75)
        raise
    print("在本目录运行 python scripts/setup.py stop 停止工作台。")


def run(action, verify):
    if action == "doctor":
        doctor()
    elif action == "verify":
        verify()
    else:
        if action == "stop" and not STATE.exists():
            print("本目录没有正在运行的工作台。")
            return
        create_state()
        with lock("windows.setup.lock") as acquired:
            if not acquired:
                raise SystemExit("安装或停止操作仍在进行中，请稍候。")
            if action == "stop":
                stop()
            else:
                setup(verify)


if __name__ == "__main__":
    supervise()
