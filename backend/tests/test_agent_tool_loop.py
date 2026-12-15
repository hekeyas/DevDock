"""Exercise the real embedded graph, without a network or model account."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import agent_settings, project_agent, workbench_agent
from app.services.page_skills import load


# An actual stdio subprocess chooses calls from the observations it receives.
CLI = r"""#!/usr/bin/env python3
import json, sys
def send(**data):
    print(json.dumps(data), flush=True)
def receive():
    return json.loads(sys.stdin.readline())
assert sys.argv[1:3] == ['app-server', '--stdio']
send(id=receive()['id'], result={})
assert receive()['method']=='initialized'
start=receive()
assert start['method']=='thread/start'
params=start['params']
assert params['environments']==[] and params['ephemeral'] and params['sandbox']=='read-only'
tools = [item['name'] for item in params['dynamicTools']]
send(id=start['id'],result={"thread":{"id":"thread1"},"model":"offline-fixture"})
turn = receive()
assert turn['method']=='turn/start'
send(id=turn['id'],result={"turn":{"id":"turn1"}})
context=dict(threadId="thread1",turnId="turn1")
def call(name,arg):
    assert 'devdock_' + name in tools
    send(id=name,method="item/tool/call",params=dict(**context,callId=str(call.n),tool="devdock_"+name,arguments={"argument":arg}))
    result=receive()["result"]
    call.n+=1
    usage()
    return json.loads(result["contentItems"][0]["text"])
call.n=0
def usage():
    send(method="thread/tokenUsage/updated",params=dict(**context,tokenUsage={"total":{"inputTokens":100*call.n,"outputTokens":3*call.n}}))
if 'devdock_task' in tools:
    report=call("task","追踪应用入口")
    final=dict(reply=report["report"],action="answer",target="",value="",visibility="private")
else:
    first=call("list_files","readme")
    doc=call("read_file",first["paths"][0])
    source=call("read_file",doc["content"].strip())
    assert "error" in call("read_file","../secret") and source["path"]=="src/start.txt"
    final=dict(reply=source["content"])
send(method="item/completed",params=dict(**context,item={"type":"agentMessage","text":json.dumps(final)}))
call.n+=1
usage()
send(method="turn/completed",params=dict(**context,turn={"id":"turn1","status":"completed"}))
"""


class ToolLoopTest(unittest.TestCase):
    def test_delegated_graph_follows_file_reference_and_rejects_outside_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            root = folder / "checkout"
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (folder / "secret").write_text("private")
            (root / "README.md").write_text("src/start.txt")
            (root / "src").mkdir()
            (root / "src/start.txt").write_text("从 server.main 启动")
            fake = folder / "codex"
            fake.write_text(CLI)
            fake.chmod(0o700)
            connection = agent_settings.Connection(
                provider="codex", model="offline-fixture"
            )

            def child(repo_id, brief):
                self.assertEqual(repo_id, 7)
                return project_agent.ask(
                    root,
                    brief,
                    [],
                    load("/local/7/agent"),
                    connection=connection,
                    read_only=True,
                    suggest_memory=False,
                )

            row = {
                "id": 7,
                "full_name": "demo/app",
                "directory": str(root),
                "status": "ready",
            }
            with patch.dict(
                os.environ,
                {
                    "PATH": str(folder) + os.pathsep + os.environ["PATH"],
                    "CODEX_HOME": tmp,
                    "DEVDOCK_DEERFLOW_PYTHON": "/absent",
                },
            ):
                answer = workbench_agent.plan(
                    "入口在哪里？",
                    [],
                    [row],
                    tmp,
                    load("/local/7"),
                    connection=connection,
                    delegate=child,
                )
            self.assertEqual(answer["reply"], "从 server.main 启动")
            self.assertIsNone(answer["action"])
            self.assertEqual(answer["context"]["calls"], [{"tool": "task", "ok": True}])
            delegation = answer["context"]["delegation"]
            self.assertEqual(delegation["files"], ["README.md", "src/start.txt"])
            self.assertFalse(delegation["calls"][-1]["ok"])
            self.assertNotIn('"private"', json.dumps(delegation))
