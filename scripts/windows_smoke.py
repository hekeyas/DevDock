"""End-to-end test for a disposable Windows checkout in CI."""

import http.client
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]


def api(route, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", 3100, timeout=60)
    try:
        conn.request(
            "GET" if body is None else "POST",
            "/api/v1/desktop/checkouts" + route,
            None if body is None else json.dumps(body),
            {"X-DevDock-Client": "desktop", "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise AssertionError((route, response.status, response.read(400)))
        return json.loads(response.read())
    finally:
        conn.close()


def exercise(folder):
    folder.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", folder, *args], check=True)

    git("init", "-b", "main")
    file = "项目 示例.py"
    (folder / file).write_bytes("def greet():\r\n    return '你好'\r\n".encode())
    git("add", ".")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-m",
        "test",
    )
    git("branch", "dev")
    row = api("/import", {"directory": str(folder)})
    route = "/" + str(row["id"])
    assert api(route)["state"]["branch"] == "main"
    assert (
        api(route + "/branch", {"ref": "refs/heads/dev", "expected": "main"})["branch"]
        == "dev"
    )
    graph = api(route + "/map")
    query = urlencode(dict(path=file, line=1, version=graph["version"]))
    assert "你好" in api(route + "/map/source?" + query)["lines"][1]
    (folder / "added.txt").write_bytes(b"hello\r\n")
    assert "hello" in str(api(route + "/diff?path=added.txt")["sections"])
    if sys.platform == "win32":
        link = api(route + "/editor?" + urlencode({"file": file}), {})
        assert link["desktop"] and link["url"].startswith("vscode://file/")
        assert "%20" in link["url"] and link["url"].endswith(".py")
    return route


def main():
    if sys.platform != "win32" or (ROOT / ".local").exists():
        raise SystemExit("Use only in a fresh disposable Windows checkout.")

    def command(action):
        subprocess.run(
            [sys.executable, "scripts/setup.py", action], cwd=ROOT, check=True
        )

    command("doctor")
    with tempfile.TemporaryDirectory() as temp:
        try:
            command("setup")
            command("verify")
            command("setup")
            route = exercise(Path(temp) / "测试 Git repo")
            command("stop")
            command("doctor")
            command("setup")
            assert api(route)["state"]["branch"] == "dev"
        finally:
            command("stop")
        command("doctor")


if __name__ == "__main__":
    main()
