"""Terminate an owned task and its child processes on the current platform."""

import os
import signal
import subprocess
from pathlib import Path


def kill_tree(process):
    if os.name != "nt":
        os.killpg(process.pid, signal.SIGKILL)
        return
    # subprocess.Popen and asyncio.subprocess.Process both expose returncode.
    if process.returncode is not None:
        return
    result = subprocess.run(
        [
            Path(os.environ["SystemRoot"]) / "System32/taskkill.exe",
            "/PID",
            str(process.pid),
            "/T",
            "/F",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode and process.returncode is None:
        process.kill()
