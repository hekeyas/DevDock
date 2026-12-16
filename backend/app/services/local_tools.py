import os
import shutil
import sys
from pathlib import Path

from app.services.local_git import PROJECT


def code_server_executable() -> str | None:
    command = os.environ.get("DEVDOCK_CODE_SERVER") or str(
        PROJECT / ".local/code-server/bin/code-server"
    )
    return shutil.which(command)


def paths() -> dict[str, str | None]:
    if sys.platform == "win32":
        code = shutil.which("code")
        for key, folder in (
            ("LOCALAPPDATA", "Programs/Microsoft VS Code"),
            ("ProgramFiles", "Microsoft VS Code"),
        ):
            if not code and (base := os.getenv(key)):
                candidate = Path(base) / folder / "Code.exe"
                if candidate.is_file():
                    code = str(candidate)
        return {"codex": shutil.which("codex"), "vscode": code}
    return {"codex": shutil.which("codex"), "code-server": code_server_executable()}
