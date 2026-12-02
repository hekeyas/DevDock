"""Install the pinned standalone code-server release into DevDock's private tools directory."""

import fcntl
import hashlib
import os
import platform
import subprocess
import tempfile
from pathlib import Path

VERSION = "4.146.0"
CHECKSUMS = {
    "macos-arm64": "aaf5fc548965bf9d9142951083877ac7391e13d1b4df3d2dbcfd739231250ea3",
    "macos-amd64": "57f4df733efc49651c7174eb32cf165c355e56aa96d307bfec5b482d33bfcbb3",
    "linux-arm64": "3df88f7f1feecce3583ab0109c5f6bf14f90ae3a44939b4257ccd9850ef37a6e",
    "linux-amd64": "cf7e82ca5fe1df664d43a43d900c3c9710f8f3403a5e8d0e18f6a12d10d7401b",
}


def install():
    system = {"Darwin": "macos", "Linux": "linux"}.get(platform.system())
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64"}.get(
        platform.machine()
    )
    target = f"{system}-{arch}"
    if target not in CHECKSUMS:
        raise SystemExit("请安装适用于本机的 code-server，并设置 DEVDOCK_CODE_SERVER。")
    state = Path(__file__).resolve().parents[1] / ".local"
    releases = state / "editor-releases"
    releases.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = f"code-server-{VERSION}-{target}"
    release = releases / name
    link = state / "code-server"
    with (releases / "install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if link.resolve() == release and os.access(
            release / "bin/code-server", os.X_OK
        ):
            print(f"code-server {VERSION} 已安装。")
            return
        with tempfile.TemporaryDirectory(dir=releases) as temporary:
            stage = Path(temporary)
            if not release.is_dir():
                archive = stage / (name + ".tar.gz")
                url = f"https://github.com/coder/code-server/releases/download/v{VERSION}/{archive.name}"
                print(f"正在下载 code-server {VERSION}（{target}）…", flush=True)
                subprocess.run(
                    [
                        "curl",
                        "--fail",
                        "--silent",
                        "--show-error",
                        "--location",
                        "--retry",
                        "3",
                        "--output",
                        str(archive),
                        url,
                    ],
                    check=True,
                )
                with archive.open("rb") as stream:
                    if (
                        hashlib.file_digest(stream, "sha256").hexdigest()
                        != CHECKSUMS[target]
                    ):
                        raise SystemExit("code-server 发布包校验失败，请重试安装。")
                subprocess.run(
                    ["tar", "-xzf", str(archive), "-C", str(stage)], check=True
                )
                (stage / name).rename(release)
            subprocess.run(
                [str(release / "bin/code-server"), "--version"],
                env={**os.environ, "XDG_DATA_HOME": temporary},
                check=True,
            )
            alias = stage / "current"
            alias.symlink_to(release.relative_to(state))
            os.replace(alias, link)


if __name__ == "__main__":
    install()
