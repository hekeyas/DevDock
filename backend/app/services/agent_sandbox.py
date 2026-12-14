"""Execute an approved argv on a disposable, filtered copy. Never run on the checkout."""

import os
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.services.agent_files import eligible, snapshot
from app.services.errors import DesktopError

# System tools and runtimes, with no inherited user configuration or network.
MAC_PROFILE = """
(version 1)
(deny default)
(import "system.sb")
(deny network*)
(allow process-fork process-exec sysctl-read)
(allow file-read-metadata)
(allow file-read* (subpath "/System") (subpath "/usr/bin") (subpath "/usr/lib")
  (subpath "/usr/libexec") (subpath "/usr/share") (subpath "/bin")
  (subpath "/Library/Developer/CommandLineTools") (subpath "/Applications/Xcode.app")
  (subpath "/opt/homebrew/Cellar") (subpath "/opt/homebrew/bin")
  (subpath "/usr/local/bin") (subpath "/usr/local/lib")
  (subpath "/private/var/db/timezone") (literal "/private/etc/localtime")
  (literal "/dev/random") (literal "/dev/urandom") (literal "/dev/null"))
(allow file-write-data (literal "/dev/null"))
(allow file-read* file-write* (subpath (param "SCRATCH")))
"""
MAX_FILES = 6000
MAX_BYTES = 64 * 1024 * 1024
OUTPUT_LIMIT = 6000
PATH = "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"


def backend():
    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file():
        return "sandbox-exec"
    if sys.platform == "linux" and Path("/usr/bin/bwrap").is_file():
        return "bubblewrap"
    return None


def materialize(root, paths, drafts, files, folder):
    """Copy only Git-visible regular text. A proposal remains entirely in memory."""
    total = count = omitted = 0
    for path in sorted(set(paths).union(drafts)):
        if not eligible(path):
            continue
        try:
            source, mode = snapshot(root, path, limit=2 * 1024 * 1024)
        except DesktopError:
            if path in drafts or path in files:
                raise
            omitted += 1
            continue
        if path in files and source != files[path]:
            raise DesktopError("已读取的文件发生变化，请重新开始任务。", 409)
        if path in drafts:
            source = drafts[path]
        if source is None:
            continue
        data = source.encode()
        total += len(data)
        count += 1
        if total > MAX_BYTES or count > MAX_FILES:
            raise DesktopError("工作区超过临时副本限制，请改用审阅后的本地检查。", 422)
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(mode & 0o755)
    return omitted


def _wrap(system, scratch, folder, cwd, argv, dependencies):
    if system == "sandbox-exec":
        profile = MAC_PROFILE
        args = ["/usr/bin/sandbox-exec", "-D", "SCRATCH=" + str(scratch)]
        for i, (src, dest) in enumerate(dependencies):
            dest.symlink_to(src, target_is_directory=True)
            args.extend(["-D", f"DEPS{i}={src}"])
            profile += f'(allow file-read* (subpath (param "DEPS{i}")))\n'
        return [*args, "-p", profile, *argv], folder / cwd, str(scratch / "home")
    if system == "bubblewrap":
        args = [
            "/usr/bin/bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--bind",
            str(scratch),
            "/task",
        ]
        for path in (
            "/bin",
            "/lib",
            "/lib64",
            "/usr",
            "/etc/ld.so.cache",
            "/etc/alternatives",
        ):
            if Path(path).exists():
                args += ["--ro-bind", path, path]
        for src, dest in dependencies:
            args += ["--ro-bind", str(src), "/task/" + str(dest.relative_to(scratch))]
        return (
            [*args, "--chdir", "/task/repo/" + cwd, "--", *argv],
            folder,
            "/task/home",
        )
    raise DesktopError("本机缺少命令隔离环境，已保留补丁供手动检查。", 409)


def _execute(args, cwd, home, timeout):
    env = {
        "PATH": PATH,
        "HOME": home,
        "TMPDIR": home,
        "TMP": home,
        "TEMP": home,
        "LANG": "en_US.UTF-8",
        "CI": "true",
        "NO_COLOR": "1",
        "npm_config_offline": "true",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    end = time.monotonic() + timeout
    output = bytearray()
    with (
        subprocess.Popen(
            args,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        ) as proc,
        selectors.DefaultSelector() as poll,
    ):
        poll.register(proc.stdout, selectors.EVENT_READ)
        try:
            while time.monotonic() < end:
                if not poll.select(0.15):
                    if proc.poll() is not None:
                        break
                    continue
                part = os.read(proc.stdout.fileno(), 8192)
                if not part:
                    break
                output.extend(part)
                del output[:-OUTPUT_LIMIT]
            code = proc.wait(timeout=max(0, end - time.monotonic()))
        except subprocess.TimeoutExpired:
            code = None
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return code, output.decode(errors="replace")


def run(root, paths, drafts, files, cwd, argv, timeout):
    system = backend()
    if not system:
        raise DesktopError("缺少命令隔离环境。", 409)
    if (
        not argv
        or not argv[0]
        or argv[0].startswith("-")
        or (cwd != "." and not eligible(cwd))
    ):
        raise DesktopError("无效的命令或项目相对目录。", 422)
    if system == "sandbox-exec" and argv[0] == "python3":
        python = Path("/Library/Developer/CommandLineTools/usr/bin/python3")
        if python.is_file():
            argv = [str(python), *argv[1:]]
    try:
        with tempfile.TemporaryDirectory(prefix="devdock-task-") as tmp:
            scratch = Path(tmp).resolve()
            (scratch / "home").mkdir()
            folder = scratch / "repo"
            folder.mkdir()
            omitted = materialize(root, paths, drafts, files, folder)
            if not (folder / cwd).is_dir():
                raise DesktopError("临时副本中没有该目录。", 422)
            dependencies = []
            # Existing local JS dependencies are read-only; never install packages.
            for manifest in sorted(folder.rglob("package.json"))[:32]:
                dest = manifest.parent / "node_modules"
                src = root / dest.relative_to(folder)
                if src.is_dir() and src.resolve() == src and not dest.exists():
                    dependencies.append((src, dest))
            args, workdir, home = _wrap(
                system, scratch, folder, cwd, argv, dependencies
            )
            start = time.monotonic()
            code, output = _execute(args, workdir, home, timeout)
            return {
                "ok": code == 0,
                "exit": code,
                "timeout": code is None,
                "seconds": round(time.monotonic() - start, 1),
                "output": output,
                "omitted": omitted,
            }
    except (OSError, ValueError, RuntimeError) as exc:
        raise DesktopError(
            f"临时命令未能运行（{type(exc).__name__}），请检查目录和工具。", 409
        ) from None
