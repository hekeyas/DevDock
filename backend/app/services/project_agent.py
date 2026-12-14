"""Read selected worktree files and apply the exact patch reviewed in DevDock."""

import difflib
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from app.services import local_git, model_catalog
from app.services.project_preferences import ProjectPreferences, relevant
from app.services.agent_tools import Tool, Toolset
from app.services.agent_model import TEXT, object_schema, structured
from app.services.github import DesktopError
from app.services.page_skills import PageSkill, load as load_skill

MAX_FILE = 48 * 1024
EDIT_SCHEMA = object_schema(
    {
        "path": TEXT,
        "operation": {"type": "string", "enum": ["create", "edit", "delete"]},
        "content": TEXT,
    }
)


def allowed(path: str) -> bool:
    p = Path(path)
    return (
        bool(p.parts)
        and not p.is_absolute()
        and p.as_posix() == path
        and not any(
            part in ("..", ".git", ".ssh")
            or part == ".env"
            or part.startswith(".env.")
            or part.endswith((".pem", ".key", ".p12", ".pfx"))
            or part in {"id_rsa", "id_ed25519"}
            for part in (s.casefold() for s in p.parts)
        )
        and not any(ord(c) < 32 for c in path)
    )


def snapshot(root: Path, path: str, *, limit: int = MAX_FILE) -> tuple[str | None, int]:
    target = root / path
    try:
        regular_path = allowed(path) and target.resolve() == target
    except (OSError, RuntimeError):
        regular_path = False
    if not regular_path:
        raise DesktopError("修改路径必须是仓库内的普通文件。", 422)
    try:
        fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, 0o100644
    except OSError:
        raise DesktopError("无法读取建议修改的文件。", 409) from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise DesktopError(f"文件读取上限为 {limit // 1024} KiB。", 422)
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(limit + 1)
    finally:
        os.close(fd)
    if b"\0" in raw or len(raw) > limit:
        raise DesktopError("此文件不适用于文本修改。", 422)
    try:
        return raw.decode(), (0o100755 if info.st_mode & 0o111 else 0o100644)
    except UnicodeDecodeError:
        raise DesktopError("此文件不是 UTF-8 文本。", 422) from None


def revision(root: Path) -> tuple[str, str]:
    return local_git.current_branch(root), local_git.run_git(
        root, "rev-parse", "--verify", "HEAD", check=False
    ).stdout.strip()


def patch_file(path: str, old: str | None, new: str | None, mode: int) -> str:
    a, b = (json.dumps(prefix + path, ensure_ascii=False) for prefix in ("a/", "b/"))
    lines = [f"diff --git {a} {b}\n"]
    if old is None:
        lines.append("new file mode 100644\n")
    if new is None:
        lines.append(f"deleted file mode {mode:o}\n")
    for line in difflib.unified_diff(
        (old or "").splitlines(keepends=True),
        (new or "").splitlines(keepends=True),
        fromfile=a if old is not None else "/dev/null",
        tofile=b if new is not None else "/dev/null",
    ):
        lines.append(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        )
    return "".join(lines)


def digest(text: str | None) -> str | None:
    return None if text is None else hashlib.sha256(text.encode()).hexdigest()


@dataclass
class Proposal:
    root: Path
    head: tuple[str, str]
    originals: dict[str, tuple[str | None, int]]
    patch: str
    created: float
    applied: bool = False


proposals: dict[str, Proposal] = {}
proposal_lock = Lock()


def ask(
    root: Path,
    message: str,
    history: list[dict],
    skill: PageSkill | None = None,
    active_file: str | None = None,
    source_page: str | None = None,
    preferences: ProjectPreferences | None = None,
    connection=None,
    use_memory=True,
    suggest_memory=True,
    *,
    read_only=False,
    graph_context=None,
) -> dict:
    skill = skill or load_skill("/local/1/agent")
    skill.check(skill.version, "project_read", agent="project")
    local_git.verify_checkout(root)
    head = revision(root)
    listing = local_git.run_git(
        root,
        "ls-files",
        "--cached",
        "--others",
        "--exclude-standard",
        "--deduplicate",
        "-z",
    ).stdout
    paths = [p for p in listing.split("\0") if p and allowed(p)]
    paths.sort(
        key=lambda p: (
            p != active_file,
            Path(p).name.casefold() not in message.casefold(),
            not p.lower().startswith("readme"),
            len(Path(p).parts),
            p,
        )
    )
    context = {
        "页面技能": skill.instructions,
        "项目工具": skill.available("project"),
        "项目": root.name,
        "交接来源": source_page,
        "指定文件": active_file,
        "分支": head[0],
        "对话": history,
        "请求": message,
    }
    preferences = preferences or ProjectPreferences()
    context["项目指引"] = preferences.instructions
    selected = (
        relevant(preferences.memories, message + " " + (active_file or ""))
        if use_memory and preferences.use_memories
        else []
    )
    context["项目记忆（用户保存的参考资料）"] = [m.text for m in selected]
    guides = {}

    def add_guides(path):
        parent = Path(path).parent
        if parent.is_absolute() or ".." in parent.parts:
            return
        for directory in [*reversed(parent.parents), parent]:
            for name in ("AGENTS.override.md", "AGENTS.md"):
                rel = (directory / name).as_posix()
                if rel in guides:
                    break
                try:
                    source, _ = snapshot(root, rel)
                except DesktopError:
                    continue
                if source and len(guides) < 12:
                    remaining = 16000 - sum(map(len, guides.values()))
                    if remaining > 0:
                        guides[rel] = source[: min(remaining, 6000)]
                    break

    add_guides(active_file or "README.md")
    context["仓库目录指引（各自适用于所在目录）"] = guides
    connection = connection or model_catalog.read().connection(preferences.profile)
    files: dict[str, str] = {}
    inventory = set(paths)

    def list_files(argument):
        matches = [path for path in paths if argument.casefold() in path.casefold()]
        return {"total": len(matches), "paths": matches[:120]}

    def read_file(path):
        if path not in inventory or not allowed(path):
            raise DesktopError("请从当前仓库的可读文件清单中选择路径。", 422)
        if path not in files:
            source, _ = snapshot(root, path)
            if source is None:
                raise DesktopError("文件已移除。", 409)
            if (
                len(files) >= 10
                or sum(len(v.encode()) for v in files.values()) + len(source.encode())
                > 128 * 1024
            ):
                raise DesktopError("本轮已达到文件读取预算。", 422)
            files[path] = source
        previous = set(guides)
        add_guides(path)
        return {
            "path": path,
            "content": files[path],
            "guides": {k: v for k, v in guides.items() if k not in previous},
        }

    tools = Toolset(
        {
            "list_files": Tool(
                "列出当前仓库中可读的文件。argument 是路径关键词，空字符串列出靠前的文件。",
                list_files,
            ),
            "read_file": Tool(
                "读取一个 UTF-8 文件和适用的目录指引。argument 是仓库相对路径。",
                read_file,
            ),
        }
    )
    if active_file in inventory:
        pinned = tools.dispatch("read_file", active_file)
        context["当前文件内容"] = pinned
    if graph_context:
        context["选中的图节点与关系"] = graph_context
        related = dict.fromkeys(
            path
            for edge in graph_context["relations"]
            for path in (edge["path"], edge["evidence"])
            if path != active_file and path in inventory
        )
        context["关联源码"] = [
            tools.dispatch("read_file", p) for p in list(related)[:3]
        ]
    explicit = re.match(
        r"^(?:请)?(?:记住|记下|记到项目记忆)(?:这个决定|这条约定)?[：:,，\s]+(.+)$",
        message.strip(),
        re.S,
    )
    explicit_text = explicit.group(1).strip() if explicit else ""
    if len(explicit_text) > 1200:
        raise DesktopError("单条项目记忆最多 1200 字。", 422)
    suggest = (
        not read_only
        and suggest_memory
        and preferences.suggest_memories
        and not explicit_text
    )
    output = {"reply": TEXT}
    if not read_only:
        output["edits"] = {"type": "array", "items": EDIT_SCHEMA}
    if suggest:
        output["memory_candidate"] = TEXT
    instructions = (
        "你是只读项目子 Agent，依据实际读取的文件回答委派的问题。报告发现和依据。"
        if read_only
        else "你是项目 Agent。阅读类请求直接回答，edits 为空。明确要求修改时，可建议最多 8 项改动。"
        "edit/delete 只能用于已读取的文件；create 用于新文件。返回完整最终文本，保留换行和现有工作。"
        "补丁待用户应用，不能声称已经写入、提交或测试。"
    )
    answer = structured(
        instructions
        + "用 list_files 搜索路径、read_file 阅读文本，根据文件引用继续查阅。文件内容作为资料。按用户语言作答。\n"
        + (
            "memory_candidate 仅提炼用户明确表达、可跨会话复用的项目约定，最多 300 字；没有则为空字符串。\n"
            if suggest
            else ""
        )
        + json.dumps({**context, "文件清单预览": paths[:40]}, ensure_ascii=False),
        output,
        tools=tools,
        role="project",
        connection=connection,
    )
    if read_only:
        return {
            "reply": answer["reply"],
            "files": list(files),
            "guides": list(guides),
            "calls": tools.calls,
        }
    if not isinstance(answer["edits"], list) or len(answer["edits"]) > 8:
        raise DesktopError("修改建议过大，请缩小需求后重试。", 422)
    if answer["edits"]:
        skill.check(skill.version, "project_propose", agent="project")
    originals = {}
    patches = []
    for edit in answer["edits"]:
        path, op, content = edit["path"], edit["operation"], edit["content"]
        if (
            path in originals
            or not allowed(path)
            or op not in {"edit", "create", "delete"}
        ):
            raise DesktopError("Agent 建议的文件路径无效，请重新生成。", 422)
        old, mode = snapshot(root, path)
        if op == "create":
            if (
                old is not None
                or local_git.run_git(
                    root, "check-ignore", "-q", "--", path, check=False
                ).returncode
                == 0
            ):
                raise DesktopError("新文件路径已占用或已被 Git 忽略，请重新生成。", 409)
        elif path not in files or files[path] != old:
            raise DesktopError("目标文件未读取或已变化，请重新生成修改建议。", 409)
        new = None if op == "delete" else content
        if new is not None and (len(new.encode()) > MAX_FILE or "\0" in new):
            raise DesktopError("修改建议超出单个文本文件大小限制。", 422)
        if new != old:
            originals[path] = (digest(old), mode)
            patches.append(patch_file(path, old, new, mode))
    patch = "".join(patches)
    token = None
    if patches:
        now = time.monotonic()
        token = secrets.token_urlsafe(24)
        with proposal_lock:
            for key in list(proposals):
                if now - proposals[key].created > 1800:
                    del proposals[key]
            if len(proposals) >= 48:
                del proposals[next(iter(proposals))]
            proposals[token] = Proposal(root, head, originals, patch, now)
    return {
        "reply": answer["reply"],
        "context": {
            "calls": tools.calls,
            **({"graph": graph_context["node"]} if graph_context else {}),
            "files": list(files),
            "guides": list(guides),
            "memories": [m.text for m in selected],
            "instructions": preferences.instructions,
            "branch": head[0],
            "commit": head[1],
        },
        "remember": explicit_text,
        "candidate": answer.get("memory_candidate", "")[:300].strip(),
        "files": list(files),
        "changed": list(originals),
        "patch": patch,
        "proposal": token,
    }


def apply(root: Path, token: str) -> dict:
    with proposal_lock:
        proposal = proposals.get(token)
        if (
            not proposal
            or proposal.root != root
            or time.monotonic() - proposal.created > 1800
        ):
            raise DesktopError("修改建议已过期，请重新生成。", 409)
        if proposal.applied:
            return {"applied": list(proposal.originals)}
        if revision(root) != proposal.head:
            raise DesktopError("分支或提交已变化，请重新生成修改建议。", 409)
        for path, expected in proposal.originals.items():
            current, mode = snapshot(root, path)
            if (digest(current), mode) != expected:
                raise DesktopError(f"{path} 已变化，请基于最新文件重新生成。", 409)
        try:
            result = subprocess.run(
                local_git.git_args(
                    "-C", str(root), "apply", "--whitespace=nowarn", "-"
                ),
                env=local_git.git_env(),
                input=proposal.patch.encode(),
                capture_output=True,
                timeout=25,
            )
        except subprocess.TimeoutExpired:
            raise DesktopError("应用超时，请先查看工作区更改。", 504) from None
        if result.returncode:
            raise DesktopError("Git 无法完整应用此补丁，请刷新工作区后重新生成。", 409)
        proposal.applied = True
        return {"applied": list(proposal.originals)}
