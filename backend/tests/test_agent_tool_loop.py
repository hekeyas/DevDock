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


# The CLI fixture chooses its next call from observations it actually received.
CLI = """#!/usr/bin/env python3
import json, sys
from pathlib import Path
args = sys.argv
schema = json.loads(Path(args[args.index('--output-schema') + 1]).read_text())
prompt = sys.stdin.read()
history = json.loads(prompt.split('\\n', 2)[-1])
results = [json.loads(m['content']) for m in history if m['role'] == 'tool']
options = schema['properties']['step']['anyOf']
tools = options[0]['properties']['tool']['enum']
if 'task' in tools:
    step = ({'tool':'task','argument':'追踪应用入口'} if not results else
            {'final':{'reply':results[-1]['report'],'action':'answer','target':'','value':'','visibility':'private'}})
elif not results:
    step = {'tool':'list_files','argument':'readme'}
elif len(results)==1:
    step = {'tool':'read_file','argument':results[-1]['paths'][0]}
elif len(results)==2:
    step = {'tool':'read_file','argument':results[-1]['content'].strip()}
elif len(results)==3:
    step = {'tool':'read_file','argument':'../secret'}
else:
    assert 'error' in results[-1] and results[2]['path']=='src/start.txt'
    step = {'final':{'reply':results[2]['content']}}
Path(args[args.index('-o') + 1]).write_text(json.dumps({'step':step}))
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
                os.environ, {"PATH": str(folder) + os.pathsep + os.environ["PATH"]}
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
