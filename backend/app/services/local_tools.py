import os
import shutil

from app.services.local_git import PROJECT


def code_server_executable() -> str | None:
    command = os.environ.get("DEVDOCK_CODE_SERVER") or str(
        PROJECT / ".local/code-server/bin/code-server"
    )
    return shutil.which(command)


def paths() -> dict[str, str | None]:
    return {"codex": shutil.which("codex"), "code-server": code_server_executable()}
