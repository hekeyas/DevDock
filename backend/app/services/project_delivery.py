"""Review an exact Git tree, run a chosen check, commit, or publish the reviewed HEAD."""

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from app.services import local_git, project_agent, project_checks
from app.services.errors import DesktopError

MAX_SELECTION = 80
MAX_PATCH = 512 * 1024
STALE = "分支、文件或远程信息已变化，请刷新后重新确认。"
SHORTCUTS = {
    "/test": "test",
    "/commit": "commit",
    "/push": "push",
    "/deliver": "review",
    "/测试与提交": "review",
    "/部署": "deploy",
    "/deploy": "deploy",
}


def shortcut(message: str) -> dict | None:
    action = SHORTCUTS.get(message.strip())
    if not action:
        return None
    return {
        "reply": "请打开 AI 部署识别项目，核对安装方式后再启动。"
        if action == "deploy"
        else "请在下方核对当前工作区，再选择要执行的操作。",
        "workflow": action,
        "files": [],
        "changed": [],
    }


def _git(root, *args, **kwargs):
    return local_git.run_git(root, *args, **kwargs).stdout.rstrip("\n")


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def file_state(root, path):
    text, mode = project_agent.snapshot(root, path, limit=MAX_PATCH)
    return _hash((project_agent.digest(text), mode))


def _remote(root, name):
    # Both fetch and push URLs must identify the checkout registered in DevDock.
    if local_git.github_name(name) != name or not local_git.same_origin(root, name):
        return None
    urls = _git(
        root, "remote", "get-url", "--push", "--all", "origin", check=False
    ).splitlines()
    if len(urls) != 1 or ":" not in urls[0]:
        return None
    if (local_git.github_name(urls[0]) or "").casefold() != name.casefold():
        return None
    url = local_git.origin_url(name)
    # A push to an explicit URL still honors url.*.pushInsteadOf.
    if _git(root, "ls-remote", "--get-url", url) != url or _git(
        root, "config", "--get-regexp", r"^url\..*\.pushinsteadof$", check=False
    ):
        return None
    return url


def _guard(root):
    local_git.verify_checkout(root)
    git_dir = Path(_git(root, "rev-parse", "--absolute-git-dir"))
    if any(
        (git_dir / marker).exists()
        for marker in (
            "MERGE_HEAD",
            "CHERRY_PICK_HEAD",
            "REVERT_HEAD",
            "rebase-merge",
            "rebase-apply",
            "sequencer",
            "BISECT_START",
            "index.lock",
        )
    ) or _git(root, "ls-files", "-u"):
        raise DesktopError("请先处理仓库中的冲突或进行中的 Git 操作。", 409)


def _tree(root: Path, head: str, paths: list[str], *, publish=False):
    # Use a private index starting at HEAD. A preview also isolates new objects.
    # Other staged files are never part of the proposed tree.
    with tempfile.TemporaryDirectory(prefix="devdock-review-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        if not publish:
            objects = _git(
                root, "rev-parse", "--path-format=absolute", "--git-path", "objects"
            )
            env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = json.dumps(
                objects, ensure_ascii=False
            )
            scratch = Path(tmp) / "objects"
            scratch.mkdir()
            env["GIT_OBJECT_DIRECTORY"] = str(scratch)

        def git(*args):
            return _git(root, "--literal-pathspecs", *args, extra_env=env)

        git("read-tree", head or "--empty")
        git("add", "-A", "--", *paths)
        diff = ("diff", "--cached", "--no-textconv", "--no-ext-diff", "--no-renames")
        actual = git(*diff, "--name-only", "-z").strip("\0").split("\0")
        if sorted(actual) != sorted(paths):
            raise DesktopError(
                "所选文件中有无实际差异或路径已变化的条目，请重新选择。", 409
            )
        stats = git(*diff, "--numstat", "-z").strip("\0").split("\0")
        totals = [line.split("\t", 2) for line in stats]
        if any(not a.isdigit() or not d.isdigit() for a, d, _ in totals):
            raise DesktopError("请选择可预览的文本文件。", 422)
        patch = git("-c", "core.quotePath=false", *diff, "--patch", "--no-color")
        if len(patch.encode()) > MAX_PATCH:
            raise DesktopError("差异超过 512 KiB，请分批选择文件。", 422)
        return {
            "tree": git("write-tree"),
            "patch": patch,
            "added": sum(int(a) for a, _, _ in totals),
            "removed": sum(int(d) for _, d, _ in totals),
        }


def review(root: Path, name: str, selected: list[str] | None, suggested: dict) -> dict:
    _guard(root)
    branch, head = project_agent.revision(root)
    remote = _remote(root, name)
    upstream = ""
    ahead = None
    if remote and branch and head:
        upstream = _git(
            root, "rev-parse", "--verify", f"refs/remotes/origin/{branch}", check=False
        )
        if upstream:
            ahead = int(_git(root, "rev-list", "--count", f"{upstream}..{head}"))
    files = []
    skipped = 0
    selected_set = set(selected or [])
    for item in local_git.changes(root):
        path = item["path"]
        if not project_checks.eligible(path) or item["code"] == "AD":
            skipped += 1
            continue
        if len(files) >= 300 and path not in suggested and path not in selected_set:
            skipped += 1
            continue
        try:
            state = file_state(root, path)
        except DesktopError:
            skipped += 1
            continue
        partial = item["code"] != "??" and " " not in item["code"]
        files.append(
            {
                **item,
                "partial": partial,
                "state": state,
                "suggested": not partial and suggested.get(path) == state,
            }
        )
    files.sort(key=lambda f: not f["suggested"])
    if selected is None:
        selected = [f["path"] for f in files if f["suggested"]][:MAX_SELECTION]
    if (
        len(selected) > MAX_SELECTION
        or len(selected) != len(set(selected))
        or not set(selected).issubset(f["path"] for f in files if not f["partial"])
    ):
        raise DesktopError("文件不存在、已被忽略或不适合提交，请刷新选择。", 409)
    checks = project_checks.discover(root)
    plan = {
        "branch": branch,
        "head": head,
        "remote": remote,
        "ahead": ahead,
        "upstream": upstream,
        "selected": selected,
        "files": files,
        "skipped": skipped,
        "checks": checks,
        "patch": "",
        "added": 0,
        "removed": 0,
        "tree": "",
    }
    if selected:
        plan.update(_tree(root, head, selected))
    plan["snapshot"] = _hash([str(root), upstream, plan])
    return plan


def _identity(root):
    env = {}
    for key in ("name", "email"):
        value = _git(root, "config", "--get", "user." + key, check=False)
        if not value:
            # DevDock disables global Git config for repository commands. Read
            # only the user's identity, without enabling global hooks/helpers.
            try:
                value = subprocess.run(
                    local_git.git_args("config", "--global", "--get", "user." + key),
                    capture_output=True,
                    text=True,
                    timeout=5,
                    cwd=root,
                ).stdout.strip()
            except (OSError, subprocess.TimeoutExpired, UnicodeError):
                value = ""
        if not value:
            raise DesktopError(
                "请先在 Git 中设置 user.name 和 user.email，再提交。", 409
            )
        for role in ("AUTHOR", "COMMITTER"):
            env[f"GIT_{role}_{key.upper()}"] = value
    return env


def _commit(root, plan, message):
    message = message.strip()
    if not message or len(message) > 240 or any(ord(c) < 32 for c in message):
        raise DesktopError("请填写不超过 240 字的单行提交说明。", 422)
    paths = plan["selected"]
    if not paths:
        raise DesktopError("请先选择要提交的文件。", 422)
    head, branch = plan["head"], plan["branch"]
    env = _identity(root)
    if _tree(root, head, paths, publish=True)["tree"] != plan["tree"]:
        raise DesktopError(STALE, 409)
    parents = ["-p", head] if head else []
    sha = _git(
        root, "commit-tree", plan["tree"], *parents, "-m", message, extra_env=env
    )
    _guard(root)
    if project_agent.revision(root) != (branch, head):
        raise DesktopError(STALE, 409)
    # Compare-and-swap the reviewed branch, including the first commit.
    update = local_git.run_git(
        root,
        "update-ref",
        "-m",
        "commit: " + message,
        "refs/heads/" + branch,
        sha,
        head or "0" * len(sha),
        check=False,
    )
    if update.returncode:
        raise DesktopError("分支更新失败，请确认没有其他 Git 操作并刷新。", 409)
    try:
        local_git.run_git(
            root,
            "--literal-pathspecs",
            "restore",
            "--staged",
            "--source=" + sha,
            "--",
            *paths,
        )
    except DesktopError:
        return sha, "提交已创建，但暂存区未同步，请检查 Git 状态。"
    return sha, ""


def _push(root, name, plan, sha):
    branch = plan["branch"]
    if not sha or project_agent.revision(root) != (branch, sha):
        raise DesktopError(STALE, 409)
    if not plan["remote"] or _remote(root, name) != plan["remote"]:
        raise DesktopError("请核对 origin 与导入的 GitHub 仓库是否一致。", 409)
    ref = f"refs/heads/{branch}"
    result = local_git.run_git(
        root,
        "-c",
        "push.followTags=false",
        "push",
        "--porcelain",
        "--no-recurse-submodules",
        "--",
        plan["remote"],
        f"{sha}:{ref}",
        network=True,
        check=False,
    )
    if result.returncode:
        if any(
            s in result.stdout + result.stderr
            for s in ("non-fast-forward", "fetch first", "[rejected]")
        ):
            raise DesktopError("远端拒绝更新，请先同步分支再重试。不会强制推送。", 409)
        raise DesktopError("推送未确认，请检查 GitHub 登录、网络和分支保护规则。", 502)
    # An explicit URL does not refresh origin's local tracking ref by itself.
    tracking = "refs/remotes/origin/" + branch
    try:
        local_git.run_git(
            root, "update-ref", tracking, sha, plan["upstream"] or "0" * len(sha)
        )
    except DesktopError:
        return "推送成功，本地远程跟踪引用需要刷新。"
    return ""


def perform(root, name, request, suggested):
    action = request.action
    plan = review(root, name, request.selected, suggested)
    if action == "review":
        return plan
    if not request.confirmed or request.snapshot != plan["snapshot"]:
        raise DesktopError(STALE, 409)
    if action == "check":
        chosen = next((c for c in plan["checks"] if c["id"] == request.check_id), None)
        if not chosen:
            raise DesktopError("请重新选择当前仓库提供的检查命令。", 422)
        result = project_checks.run(root, chosen)
        return {"summary": f"{chosen['id']} · {result['status']}", "check": result}
    if not plan["branch"]:
        raise DesktopError("当前为分离 HEAD，请先切换到本地分支。", 409)
    push = action in {"commit_push", "push"}
    if push and not plan["remote"]:
        raise DesktopError("未找到与导入记录一致的 GitHub origin。", 409)
    sha = plan["head"]
    warning = ""
    messages = []
    if action in {"commit", "commit_push"}:
        sha, warning = _commit(root, plan, request.message)
        messages.append(f"已提交 {sha[:10]} · {request.message.strip()}")
    pushed = False
    if push and not warning:
        try:
            warning = _push(root, name, plan, sha)
            pushed = True
            messages.append(f"已推送到 {name} · {plan['branch']}")
        except DesktopError as exc:
            if action == "push":
                raise
            warning = f"本地提交已保留，未确认推送。{exc}"
    return {
        "summary": "。".join(messages),
        "sha": sha,
        "pushed": pushed,
        "warning": warning,
    }
