"""Open a folder picker on the desktop where the local checkout will live."""

import asyncio
import os
import shutil
import sys
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path

from app.services.github import DesktopError
from app.services.local_git import absolute_directory, existing_directory, writable_root

_active = asyncio.Lock()
_WINDOWS_PICKER = """
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.SelectedPath = $env:DEVDOCK_PICKER_PATH
if ($dialog.ShowDialog() -eq 'OK') {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    [Console]::Write($dialog.SelectedPath)
}
"""
_MAC_PICKER = """on run argv
    set startFolder to (POSIX file (item 1 of argv)) as alias
    activate
    try
        with timeout of 600 seconds
            set chosenFolder to choose folder with prompt "选择仓库的父目录" default location startFolder
        end timeout
        return POSIX path of chosenFolder
    on error number -128
        return ""
    end try
end run"""


def picker_command(initial: str | None) -> list[str]:
    try:
        folder = existing_directory(absolute_directory(initial or "~"))
    except DesktopError:
        folder = Path.home()
    if sys.platform == "win32":
        return [
            "powershell.exe",
            "-NoProfile",
            "-STA",
            "-Command",
            _WINDOWS_PICKER,
            str(folder),
        ]
    if sys.platform == "darwin":
        # The path is a script argument, including when it contains quotes or spaces.
        return ["/usr/bin/osascript", "-e", _MAC_PICKER, str(folder)]
    if sys.platform.startswith("linux") and (
        os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")
    ):
        if binary := shutil.which("zenity"):
            return [
                binary,
                "--file-selection",
                "--directory",
                "--title=选择仓库的父目录",
                "--filename=" + os.path.join(str(folder), ""),
            ]
        if binary := shutil.which("kdialog"):
            return [
                binary,
                "--title",
                "选择仓库的父目录",
                "--getexistingdirectory",
                str(folder),
            ]
    raise DesktopError("系统文件夹选择器不可用，可以直接填写父目录。", 503)


async def pick_directory(
    initial: str | None, disconnected: Callable[[], Awaitable[bool]]
) -> str | None:
    if _active.locked():
        raise DesktopError("系统文件夹选择器已打开，请先完成当前选择。", 409)
    async with _active:
        command = picker_command(initial)
        options = {}
        if sys.platform == "win32":
            # Do not interpolate file names into PowerShell source.
            options["env"] = {**os.environ, "DEVDOCK_PICKER_PATH": command.pop()}
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                **options,
            )
        except OSError:
            raise DesktopError(
                "无法打开系统文件夹选择器，可以直接填写父目录。", 503
            ) from None
        result = asyncio.create_task(process.communicate())
        try:
            async with asyncio.timeout(600):
                while not result.done():
                    await asyncio.wait({result}, timeout=1)
                    if not result.done() and await disconnected():
                        return None
            output, _ = result.result()
            if sys.platform.startswith("linux") and process.returncode == 1:
                return None
            if process.returncode:
                raise DesktopError(
                    "系统文件夹选择器未能完成，可以直接填写父目录。", 503
                )
            selected = os.fsdecode(output.removesuffix(b"\n")).removeprefix("\ufeff")
            return str(writable_root(selected)) if selected else None
        except TimeoutError:
            raise DesktopError("选择文件夹已超时，请重新打开选择器。", 408) from None
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
            await result
