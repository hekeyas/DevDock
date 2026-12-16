import asyncio
import ctypes
import errno
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from app.services.agent_files import open_source, windows_relative
from app.services.github import (
    DesktopError,
    gh_env,
    gh_executable,
    network_env,
    valid_repo_part,
)
from app.services.processes import kill_tree

PROJECT = Path(__file__).resolve().parents[3]
PROGRESS = re.compile(
    rb"(Receiving objects|Resolving deltas|Updating files):\s*(\d{1,3})%"
)
STAGES = {
    b"Receiving objects": "正在接收 Git 对象",
    b"Resolving deltas": "正在整理提交历史",
    b"Updating files": "正在检出文件",
}


def library() -> Path:
    return (
        Path(os.environ.get("DEVDOCK_REPOS_DIR") or PROJECT / "repositories")
        .expanduser()
        .resolve()
    )


def absolute_directory(value: str) -> Path:
    try:
        path = Path(value).expanduser()
        if not path.is_absolute() or "\0" in value:
            raise ValueError
        return path.resolve()
    except (OSError, ValueError, RuntimeError):
        raise DesktopError(
            "请输入本机的绝对目录路径，也可以使用 ~/ 开头的路径。", 400
        ) from None


def existing_directory(path: Path) -> Path:
    # A new clone root may not exist until the worker creates its first checkout.
    try:
        while not path.exists() and path != path.parent:
            path = path.parent
        if not path.is_dir():
            raise DesktopError("路径指向了文件，请选择文件夹。", 400)
    except OSError:
        raise DesktopError("无法访问此目录，请检查路径和访问权限。", 400) from None
    return path


def writable_root(value: str) -> Path:
    path = absolute_directory(value)
    if not os.access(existing_directory(path), os.W_OK | os.X_OK):
        raise DesktopError("此目录无法写入，请选择有写入权限的文件夹。", 400)
    return path


def browse_directories(value: str | None) -> dict:
    path = existing_directory(absolute_directory(value if value is not None else "~"))
    try:
        with os.scandir(path) as entries:
            names = sorted(
                (
                    entry.name
                    for entry in entries
                    if not entry.name.startswith(".") and entry.is_dir()
                ),
                key=str.casefold,
            )
    except OSError:
        raise DesktopError(
            "无法读取此目录，请检查权限或选择其他文件夹。", 400
        ) from None
    return {
        "directory": str(path),
        "parent": str(path.parent) if path.parent != path else None,
        "folders": names,
    }


def destination(full_name: str, root: Path) -> Path:
    parts = full_name.split("/")
    if (
        len(parts) != 2
        or not all(valid_repo_part(part) for part in parts)
        or (os.name == "nt" and not windows_relative(full_name))
    ):
        raise DesktopError("GitHub 返回了无效的仓库路径。", 400)
    target = root.joinpath(*parts)
    if target.resolve() != target:
        raise DesktopError("保存位置包含符号链接，请检查本地路径。", 409)
    return target


def git_env(*, network: bool = False):
    return {
        **(network_env() if network else gh_env()),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_LFS_SKIP_SMUDGE": "1",
        "LC_ALL": "C",
    }


def git_args(*args: str, network: bool = False) -> list[str]:
    git = shutil.which("git")
    if not git:
        raise DesktopError("请先在本机安装 Git。", 503)
    options = [
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "submodule.recurse=false",
    ]
    if network:
        helper = (
            "!" + shlex.quote(Path(gh_executable()).as_posix()) + " auth git-credential"
        )
        options.extend(
            [
                "-c",
                "credential.helper=",
                "-c",
                "credential.https://github.com.helper=" + helper,
                "-c",
                "protocol.allow=never",
                "-c",
                "protocol.https.allow=always",
            ]
        )
    return [git, *options, *args]


def run_git(
    path: Path,
    *args: str,
    network=False,
    check=True,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            git_args("--no-optional-locks", "-C", str(path), *args, network=network),
            env={**git_env(network=network), **(extra_env or {})},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=180 if network else 25,
        )
    except subprocess.TimeoutExpired:
        raise DesktopError("Git 操作超时，请稍后刷新或重试。", 504) from None
    if check and result.returncode:
        raise DesktopError("无法读取本地 Git 仓库，请检查保存目录。", 409)
    # Preserve literal carriage returns in NUL-delimited Git filenames.
    return subprocess.CompletedProcess(
        result.args,
        result.returncode,
        result.stdout.decode("utf-8", "replace"),
        result.stderr.decode("utf-8", "replace"),
    )


def origin_url(full_name: str) -> str:
    return "https://github.com/" + full_name + ".git"


def verify_checkout(path: Path):
    git_dir = path / ".git"
    if (
        path.resolve() != path
        or git_dir.is_symlink()
        or not (git_dir.is_dir() or git_dir.is_file())
    ):
        raise DesktopError("本地目录已移动或缺少 .git，请恢复目录或重新克隆。", 409)


def github_name(address: str) -> str | None:
    match = re.fullmatch(
        r"(?:(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:))?([^/]+)/([^/]+)/?",
        address.strip(),
        re.I,
    )
    if match:
        owner, name = match[1], match[2].removesuffix(".git")
        if valid_repo_part(owner) and valid_repo_part(name):
            return f"{owner}/{name}"
    return None


def import_directory(directory: str) -> tuple[Path, str]:
    folder = absolute_directory(directory)
    top = run_git(folder, "rev-parse", "--show-toplevel", check=False)
    if top.returncode:
        raise DesktopError("请选择包含 Git 工作区的文件夹。", 422)
    name = top.stdout.removesuffix("\n")
    root = Path(name.removesuffix("\r") if os.name == "nt" else name).resolve()
    verify_checkout(root)
    origin = run_git(
        root, "config", "--get", "remote.origin.url", check=False
    ).stdout.strip()
    # A relative filesystem remote such as owner/project is not a GitHub address.
    slug = github_name(origin) if ":" in origin else None
    return root, slug or root.name or str(root)


def same_origin(path: Path, full_name: str) -> bool:
    verify_checkout(path)
    result = run_git(path, "remote", "get-url", "origin", check=False)
    expected = origin_url(full_name).casefold()
    actual = result.stdout.strip().casefold()
    return result.returncode == 0 and (
        actual in {expected, expected.removesuffix(".git")}
        or (
            actual.startswith(("git@github.com:", "ssh://git@github.com/"))
            and (github_name(actual) or "").casefold() == full_name.casefold()
        )
    )


def publish(source: Path, target: Path):
    # The target may be created by another program while a large download runs.
    # Publish atomically, even when that other directory is empty.
    if sys.platform == "win32":
        # Windows rename never replaces an existing destination.
        try:
            source.rename(target)
        except FileExistsError:
            raise DesktopError(
                "目标目录已存在，请先检查目录内容，再重试。", 409
            ) from None
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        result = libc.renamex_np(
            os.fsencode(source), os.fsencode(target), 4
        )  # RENAME_EXCL
    elif sys.platform.startswith("linux"):
        result = libc.renameat2(
            -100, os.fsencode(source), -100, os.fsencode(target), 1
        )  # RENAME_NOREPLACE
    else:
        raise DesktopError("当前操作系统不支持本地克隆。", 503)
    if result:
        number = ctypes.get_errno()
        if number in (errno.EEXIST, errno.ENOTEMPTY):
            raise DesktopError("目标目录已存在，请先检查目录内容，再重试。", 409)
        raise OSError(number, os.strerror(number))


async def clone(
    full_name: str, target: Path, report: Callable[[str, int | None], None]
):
    if destination(full_name, target.parents[1]) != target:
        raise DesktopError("仓库保存路径无效。", 409)
    if target.exists():
        if (target / ".git").is_dir() and same_origin(target, full_name):
            return
        raise DesktopError("同名目录已被其他项目占用，请检查保存位置。", 409)
    env = git_env(network=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".devdock-", dir=target.parent) as tmp:
        stage = Path(tmp) / "checkout"
        process = await asyncio.create_subprocess_exec(
            *git_args(
                "clone",
                "--progress",
                "--no-recurse-submodules",
                "--",
                origin_url(full_name),
                str(stage),
                network=True,
            ),
            env=env,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        pending = b""
        try:
            async with asyncio.timeout(7200):
                while block := await process.stderr.read(8192):
                    lines = re.split(rb"[\r\n]", pending + block)
                    pending = lines.pop()[-1024:]
                    for line in lines:
                        match = PROGRESS.search(line)
                        if match:
                            report(STAGES[match[1]], min(100, int(match[2])))
                if await process.wait():
                    raise DesktopError(
                        "克隆失败，请检查 GitHub 网络连接、仓库权限和可用磁盘空间。"
                    )
            publish(stage, target)
        except TimeoutError:
            raise DesktopError("克隆超时，可重新下载。", 504) from None
        finally:
            if process.returncode is None:
                try:
                    kill_tree(process)
                except ProcessLookupError:
                    pass
                await process.wait()


def changes(path: Path, *paths: str) -> list[dict]:
    status = run_git(
        path,
        "--literal-pathspecs",
        "status",
        "--porcelain=v1",
        "-z",
        "--no-renames",
        "--untracked-files=all",
        "--",
        *paths,
    ).stdout
    return [{"code": item[:2], "path": item[3:]} for item in status.split("\0") if item]


def change_summary(path: Path) -> dict:
    verify_checkout(path)
    files = changes(path)
    return {"changes": files[:300], "change_count": len(files)}


DIFF_LIMIT = 96 * 1024


def checkout_file(relative: str) -> Path:
    parts = Path(relative)
    if (
        not relative
        or "\0" in relative
        or parts.is_absolute()
        or (os.name == "nt" and not windows_relative(relative))
        or any(p == ".." or p.lower() == ".git" for p in parts.parts)
    ):
        raise DesktopError("无效的仓库文件路径。", 422)
    return parts


def file_diff(path: Path, relative: str) -> dict:
    verify_checkout(path)
    checkout_file(relative)
    entry = next((c for c in changes(path, relative) if c["path"] == relative), None)
    if not entry:
        return {"sections": [], "message": "此文件已没有工作区更改。"}
    sections = []
    if entry["code"] == "??":
        file = path / relative
        try:
            if not file.parent.resolve().is_relative_to(path):
                raise DesktopError("文件已移出工作区。", 409)
            kind = file.lstat().st_mode
            if stat.S_ISLNK(kind):
                data = os.fsencode(os.readlink(file))
            elif stat.S_ISREG(kind):
                with os.fdopen(open_source(file), "rb") as stream:
                    data = (
                        stream.read(DIFF_LIMIT + 1)
                        if stat.S_ISREG(os.fstat(stream.fileno()).st_mode)
                        else b""
                    )
            else:
                return {"sections": [], "message": "这个条目没有可显示的文本差异。"}
        except OSError:
            raise DesktopError("文件已变化，请刷新更改列表。", 409) from None
        if b"\0" in data:
            return {"sections": [], "message": "二进制文件，无法显示文本差异。"}
        value = data[:DIFF_LIMIT].decode("utf-8", "replace")
        sections.append(
            {
                "label": "未跟踪文件",
                "patch": "\n".join("+" + line for line in value.splitlines()),
                "truncated": len(data) > DIFF_LIMIT,
            }
        )
    else:
        for label, flag, code in (
            ("已暂存", ["--cached"], entry["code"][0]),
            ("工作区", [], entry["code"][1]),
        ):
            if code == " ":
                continue
            with tempfile.TemporaryFile() as out:
                try:
                    result = subprocess.run(
                        git_args(
                            "--no-optional-locks",
                            "--literal-pathspecs",
                            "-C",
                            str(path),
                            "diff",
                            "--no-color",
                            "--no-ext-diff",
                            "--no-textconv",
                            *flag,
                            "--",
                            relative,
                        ),
                        env=git_env(),
                        stdin=subprocess.DEVNULL,
                        stdout=out,
                        stderr=subprocess.DEVNULL,
                        timeout=15,
                    )
                except subprocess.TimeoutExpired:
                    raise DesktopError("计算文件差异超时。", 504) from None
                if result.returncode:
                    raise DesktopError("Git 无法读取此文件的差异。", 409)
                out.seek(0)
                data = out.read(DIFF_LIMIT + 1)
            if data:
                sections.append(
                    {
                        "label": label,
                        "patch": data[:DIFF_LIMIT].decode("utf-8", "replace"),
                        "truncated": len(data) > DIFF_LIMIT,
                    }
                )
    return {
        "sections": sections,
        "message": None if sections else "没有可显示的文本差异。",
    }


def branches(path: Path) -> list[dict]:
    data = run_git(
        path,
        "for-each-ref",
        "--format=%(refname)%00%(objectname)%00%(symref)",
        "refs/heads",
        "refs/remotes",
    ).stdout
    result = []
    for line in data.splitlines():
        ref, sha, symbolic = line.split("\0")
        if not symbolic:
            _, kind, name = ref.split("/", 2)
            result.append(
                {"ref": ref, "name": name, "sha": sha, "remote": kind == "remotes"}
            )
    return result


def current_branch(path: Path) -> str:
    return (
        run_git(path, "symbolic-ref", "-q", "HEAD", check=False)
        .stdout.strip()
        .removeprefix("refs/heads/")
    )


def switch_branch(path: Path, ref: str, expected: str) -> str:
    verify_checkout(path)
    branch = current_branch(path)
    if branch != expected:
        raise DesktopError("当前分支已变化，请刷新后重新选择。", 409)
    refs = {item["ref"]: item for item in branches(path)}
    if ref not in refs:
        raise DesktopError("分支已不存在，请刷新分支列表。", 404)
    item = refs[ref]
    name = item["name"]
    options = ["--no-overwrite-ignore", "--no-guess", "--no-recurse-submodules"]
    if item["remote"]:
        _, _, name = name.partition("/")
        if f"refs/heads/{name}" in refs:
            raise DesktopError("本机已有同名分支，请直接选择该本地分支。", 409)
        if not name or name.startswith("-"):
            raise DesktopError("这个远程分支不能直接建立同名本地分支。", 422)
        options.extend(["--track", "-c", name, "--", ref])
    else:
        options.extend(["--", name])
    switched = run_git(path, "switch", *options, check=False)
    if switched.returncode:
        reason = switched.stderr.lower()
        if "worktree" in reason or "already checked out" in reason:
            raise DesktopError("该分支已在另一个 Git 工作区打开。", 409)
        if "overwritten" in reason or "local changes" in reason:
            raise DesktopError(
                "切换会覆盖工作区文件。请先提交或暂存到 Git stash，再切换。", 409
            )
        raise DesktopError("Git 无法切换此分支，请检查是否有进行中的合并或变基。", 409)
    return name


def details(path: Path) -> dict:
    verify_checkout(path)
    branch = current_branch(path)
    head = run_git(path, "rev-parse", "--verify", "HEAD", check=False)
    refs = branches(path)
    commits = []
    if refs or head.returncode == 0:
        data = run_git(
            path,
            "log",
            "--topo-order",
            "-61",
            "--format=%H%x00%P%x00%s%x00%an%x00%aI",
            "-z",
            "--branches",
            "--remotes",
            *(["HEAD"] if head.returncode == 0 else []),
            "--",
        ).stdout
        fields = iter(data.removesuffix("\0").split("\0"))
        for sha, parents, subject, author, date in zip(
            fields, fields, fields, fields, fields
        ):
            commits.append(
                {
                    "sha": sha,
                    "parents": parents.split(),
                    "subject": subject,
                    "author": author,
                    "date": date,
                }
            )
    return {
        "branch": branch or head.stdout.strip()[:12],
        "head_sha": head.stdout.strip() if head.returncode == 0 else None,
        "detached": not bool(branch),
        "branches": refs,
        **change_summary(path),
        "commits": commits[:60],
        "more_commits": len(commits) > 60,
    }


def pull(path: Path, full_name: str) -> str:
    if not same_origin(path, full_name):
        raise DesktopError("origin 已更改，请在本地 Git 客户端检查远程地址。", 409)
    if changes(path):
        raise DesktopError("工作区有未提交的更改，请先在本地处理后再拉取。", 409)
    branch = run_git(
        path, "symbolic-ref", "--short", "-q", "HEAD", check=False
    ).stdout.strip()
    if not branch:
        raise DesktopError("当前处于分离 HEAD 状态，请先在本地切换到跟踪分支。", 409)
    remote = run_git(
        path, "config", "--get", f"branch.{branch}.remote", check=False
    ).stdout.strip()
    if remote != "origin":
        raise DesktopError("当前分支未跟踪 origin，请先在本地设置上游分支。", 409)
    before = run_git(path, "rev-parse", "--verify", "HEAD", check=False).stdout
    result = run_git(
        path,
        "-c",
        "merge.autostash=false",
        "-c",
        "url.https://github.com/.insteadOf=git@github.com:",
        "-c",
        "url.https://github.com/.insteadOf=ssh://git@github.com/",
        "pull",
        "--ff-only",
        "--no-rebase",
        "--no-recurse-submodules",
        network=True,
        check=False,
    )
    if result.returncode:
        if "fast-forward" in result.stderr:
            raise DesktopError("本地与远程历史已分叉，请在本地处理后再拉取。", 409)
        raise DesktopError("拉取失败，请检查网络、仓库权限和上游分支。", 502)
    after = run_git(path, "rev-parse", "--verify", "HEAD", check=False).stdout
    return "当前分支已是最新。" if before == after else "已快进到远程最新提交。"
