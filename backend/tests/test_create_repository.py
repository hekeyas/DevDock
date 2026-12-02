import json
import subprocess
import unittest
from unittest.mock import patch

from app.api import desktop
from app.services import github


def response(body, error=""):
    return subprocess.CompletedProcess([], int(bool(error)), json.dumps(body), error)


class CreateRepositoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = self.enterContext(
            patch.object(github, "connection", return_value="device")
        )
        self.enterContext(
            patch.object(github, "gh_executable", return_value="fixture-gh")
        )
        self.enterContext(patch.object(github, "gh_env", return_value={}))
        self.run_cli = self.enterContext(patch.object(github.subprocess, "run"))
        self.account = response({"login": "Octocat"})

    async def create(self, name="demo", **options):
        req = desktop.CreateRepositoryRequest(owner="octocat", name=name, **options)
        return await desktop.create_repository(req)

    async def test_personal_creation_uses_json_and_returns_a_list_item(self):
        for options in (
            {},
            {"visibility": "public", "auto_init": True, "description": '@file "示例"'},
        ):
            with self.subTest(options=options):
                repo = {
                    "id": 42,
                    "full_name": "Octocat/demo",
                    "language": None,
                    "pushed_at": None,
                    "default_branch": "main",
                    "description": options.get("description") or None,
                    "visibility": options.get("visibility", "private"),
                }
                self.run_cli.side_effect = [
                    self.account,
                    response({**repo, "other": "ignored"}),
                ]
                self.assertEqual(await self.create(" demo ", **options), repo)
                args, kwargs = self.run_cli.call_args
                self.assertEqual(
                    args[0],
                    [
                        "fixture-gh",
                        "api",
                        "--hostname",
                        "github.com",
                        "--method",
                        "POST",
                        "--input",
                        "-",
                        "user/repos",
                    ],
                )
                self.assertEqual(
                    json.loads(kwargs["input"]),
                    {
                        "name": "demo",
                        "private": repo["visibility"] == "private",
                        "description": options.get("description", ""),
                        "auto_init": options.get("auto_init", False),
                    },
                )

    async def test_invalid_name_or_stale_account_cannot_write(self):
        for name in ("", ".GIT", "../bad", "a" * 101):
            with (
                self.subTest(name=name),
                self.assertRaises(github.DesktopError) as refusal,
            ):
                await self.create(name)
            self.assertEqual(refusal.exception.status, 422)
        self.run_cli.assert_not_called()
        self.source.return_value = "disconnected"
        with self.assertRaises(github.DesktopError) as logged_out:
            await self.create()
        self.assertEqual(logged_out.exception.status, 401)
        self.run_cli.assert_not_called()
        self.source.return_value = "device"
        self.run_cli.return_value = response({"login": "another-account"})
        with self.assertRaisesRegex(github.DesktopError, "账号已变更"):
            await self.create()
        self.run_cli.assert_called_once()
        self.assertNotIn("POST", self.run_cli.call_args.args[0])

    async def test_github_failure_and_uncertain_outcome_do_not_retry(self):
        for failure, status, message in (
            (
                response(
                    {"errors": [{"message": "name already exists on this account"}]},
                    "gh: Repository creation failed (HTTP 422)",
                ),
                409,
                "同名",
            ),
            (response({}, "gh: Forbidden (HTTP 403)"), 403, "写入权限"),
            (subprocess.TimeoutExpired("fixture-gh", 20), 504, "请先刷新"),
        ):
            with self.subTest(status=status):
                self.run_cli.reset_mock()
                self.run_cli.side_effect = [self.account, failure]
                with self.assertRaisesRegex(github.DesktopError, message) as denied:
                    await self.create()
                self.assertEqual(denied.exception.status, status)
                self.assertEqual(self.run_cli.call_count, 2)
