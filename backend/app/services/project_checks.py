"""Discover fixed test/build commands. Only a user-confirmed choice is executed."""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from app.services import local_git, project_agent
from app.services.agent_files import eligible as eligible
from app.services.errors import DesktopError
from app.services.processes import kill_tree

TIMEOUT = 180
OUTPUT_LIMIT = 16 * 1024


def discover(root: Path) -> list[dict]:
    listing = local_git.run_git(
        root, "ls-files", "--cached", "--others", "--exclude-standard", "-z"
    ).stdout
    manifests = {
        "package.json",
        "pyproject.toml",
        "pytest.ini",
        "go.mod",
        "Cargo.toml",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
    }
    directories = set()
    for name in listing.split("\0"):
        if name.rsplit("/", 1)[-1] not in manifests and not name.endswith(".py"):
            continue
        path = Path(name)
        if path.name in manifests:
            directory = path.parent
        elif path.parent.name == "tests" and path.name.startswith("test"):
            directory = path.parent.parent
        else:
            continue
        if (
            eligible(name)
            and (root / path).is_file()
            and (root / path).resolve() == root / path
        ):
            directories.add(directory)

    result = []
    for directory in sorted(directories, key=lambda d: (len(d.parts), str(d)))[:40]:
        folder = root / directory

        def has(file):
            target = folder / file
            return target.is_file() and target.resolve() == target

        def add(argv, script=""):
            command = shlex.join(argv)
            result.append(
                {
                    "id": command
                    if directory == Path(".")
                    else f"{directory.as_posix()} · {command}",
                    "directory": directory.as_posix(),
                    "command": command,
                    "argv": argv,
                    "script": script[:500],
                    "revision": project_agent.digest(script),
                }
            )

        if has("package.json"):
            try:
                raw, _ = project_agent.snapshot(
                    root, (directory / "package.json").as_posix(), limit=512 * 1024
                )
                package = json.loads(raw or "{}")
                scripts = package.get("scripts", {})
                manager = str(package.get("packageManager", "")).split("@")[0]
                if manager not in {"pnpm", "yarn", "npm", "bun"}:
                    manager = next(
                        (
                            tool
                            for lock, tool in (
                                ("pnpm-lock.yaml", "pnpm"),
                                ("yarn.lock", "yarn"),
                                ("bun.lock", "bun"),
                                ("bun.lockb", "bun"),
                            )
                            if has(lock)
                        ),
                        "npm",
                    )
                if isinstance(scripts, dict):
                    for key in (
                        "test",
                        "test:unit",
                        "test:ci",
                        "build",
                        "typecheck",
                        "lint",
                        *sorted(k for k in scripts if re.fullmatch(r"test:[\w:-]+", k))[
                            :8
                        ],
                    ):
                        script = scripts.get(key)
                        if (
                            isinstance(script, str)
                            and script.strip()
                            and "no test specified" not in script
                        ):
                            add([manager, "run", key], script)
            except (DesktopError, ValueError, AttributeError, RecursionError):
                pass
        if (
            has("pyproject.toml")
            or has("pytest.ini")
            or (folder / "tests").is_dir()
            and any((folder / "tests").glob("test*.py"))
        ):
            python = (
                ".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python"
            )
            if not (folder / python).is_file():
                python = "python" if os.name == "nt" else "python3"
            if (folder / "tests").is_dir() and not (folder / "tests").is_symlink():
                add([python, "-m", "unittest", "discover", "-s", "tests"])
            add([python, "-m", "pytest", "-q"])
        for file, command in (
            ("go.mod", ["go", "test", "./..."]),
            ("Cargo.toml", ["cargo", "test"]),
            ("pom.xml", ["mvn", "test"]),
            ("build.gradle", ["gradle", "test"]),
            ("build.gradle.kts", ["gradle", "test"]),
        ):
            if has(file):
                add(command)
    return list({item["id"]: item for item in result}.values())


def run(root: Path, check: dict) -> dict:
    directory = root / check["directory"]
    if directory.resolve() != directory or not directory.is_dir():
        raise DesktopError("测试目录已变化，请重新检查。", 409)
    env = {
        key: os.environ[key]
        for key in (
            "PATH",
            "HOME",
            "LANG",
            "TMPDIR",
            "USER",
            "JAVA_HOME",
            "GOPATH",
            "CARGO_HOME",
        )
        if key in os.environ
    }
    env.update(CI="true", NO_COLOR="1", GIT_TERMINAL_PROMPT="0")
    argv = check["argv"]
    if os.name == "nt":
        env["PYTHONUTF8"] = "1"
        for key in (
            "SYSTEMROOT",
            "COMSPEC",
            "PATHEXT",
            "USERPROFILE",
            "TEMP",
            "TMP",
            "APPDATA",
            "LOCALAPPDATA",
        ):
            if key in os.environ:
                env[key] = os.environ[key]
        program = str(directory / argv[0]) if "/" in argv[0] else shutil.which(argv[0])
        if not program:
            raise DesktopError("请先安装所选的项目检查工具。", 409)
        argv = [program, *argv[1:]]
    started = time.monotonic()
    with tempfile.TemporaryFile() as log:
        try:
            process = subprocess.Popen(
                argv,
                cwd=directory,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError:
            raise DesktopError(
                "无法启动检查，请确认本机已安装所选工具和项目依赖。", 409
            ) from None
        try:
            code = process.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                kill_tree(process)
            except ProcessLookupError:
                pass
            process.wait()
            code = None
        size = log.seek(0, os.SEEK_END)
        log.seek(max(0, size - OUTPUT_LIMIT))
        output = log.read(OUTPUT_LIMIT).decode("utf-8", "replace")
    no_tests = "unittest" in check["argv"] and "Ran 0 tests" in output
    status = (
        "超时"
        if code is None
        else "未发现测试"
        if no_tests
        else "通过"
        if code == 0
        else "失败"
    )
    return {
        "status": status,
        "code": code,
        "elapsed": round(time.monotonic() - started, 1),
        "truncated": size > OUTPUT_LIMIT,
        "output": output,
    }
