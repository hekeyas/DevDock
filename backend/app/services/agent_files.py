"""Shared file boundary for repository indexing, agent reads and edits."""

import os
import stat
from pathlib import Path

from app.services.errors import DesktopError

MAX_FILE = 48 * 1024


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


EXCLUDED = {
    "node_modules",
    "dist",
    "build",
    "coverage",
    ".next",
    "out",
    "target",
    ".venv",
    "venv",
    "__pycache__",
    ".cache",
    ".pytest_cache",
    ".turbo",
}


def eligible(path: str) -> bool:
    return (
        allowed(path)
        and not EXCLUDED.intersection(part.casefold() for part in Path(path).parts)
        and Path(path).name.casefold() not in {".npmrc", ".pypirc", ".netrc"}
        and "\ufffd" not in path
    )
