import json
import sys
from importlib.util import find_spec
import os
import shutil
import signal
import time
from contextvars import ContextVar
import subprocess
import tempfile
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from threading import BoundedSemaphore, Timer
from urllib.parse import urlencode, urlsplit

from app.services import agent_settings
from app.services.agent_tools import Toolset
from app.services import agent_progress
from app.services.errors import DesktopError, ToolBudgetExceeded

LIMIT = BoundedSemaphore(2)
TEXT = {"type": "string"}
_deadline = ContextVar("agent_deadline", default=None)


def remaining_seconds():
    deadline = _deadline.get()
    return max(0, deadline - time.monotonic()) if deadline else 440


def object_schema(properties: dict) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


def _codex(
    prompt: str, schema_data: dict, options: agent_settings.AgentOptions
) -> dict:
    cli = shutil.which("codex")
    if not cli:
        raise DesktopError("请先在本机安装 Codex CLI 并运行 codex login。", 503)
    flags = []
    if options.model:
        flags.extend(["--model", options.model])
    if options.effort:
        flags.extend(["-c", "model_reasoning_effort=" + json.dumps(options.effort)])
    with tempfile.TemporaryDirectory(prefix="devdock-agent-") as tmp:
        schema = Path(tmp, "schema.json")
        output = Path(tmp, "draft.json")
        schema.write_text(json.dumps(schema_data))
        result = subprocess.run(
            [
                cli,
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--ignore-user-config",
                "--sandbox",
                "read-only",
                "--disable",
                "shell_tool",
                "--disable",
                "unified_exec",
                "--disable",
                "apps",
                "--disable",
                "plugins",
                "-c",
                'web_search="disabled"',
                *flags,
                "--output-schema",
                str(schema),
                "-o",
                str(output),
                "-",
            ],
            cwd=tmp,
            input=prompt,
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=150,
            env={
                k: v
                for k, v in os.environ.items()
                if k not in {"GH_TOKEN", "GITHUB_TOKEN", "DATABASE_URL"}
            },
        )
        if result.returncode:
            raise DesktopError(
                "Codex 生成失败，请检查本机 codex login 状态和网络后重试。", 503
            )
        return json.loads(output.read_bytes())


def provider_json(connection, method, path, payload=None, *, timeout=150):
    url = urlsplit(connection.base_url)
    client_type = HTTPSConnection if url.scheme == "https" else HTTPConnection
    client = client_type(url.hostname, url.port, timeout=timeout)
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    key = connection.api_key.get_secret_value() if connection.api_key else ""
    if connection.vendor == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    elif key:
        headers["Authorization"] = "Bearer " + key
    try:
        client.request(
            method,
            url.path.rstrip("/") + path,
            json.dumps(payload).encode() if payload is not None else None,
            headers,
        )
        response = client.getresponse()
        if response.status in (401, 403):
            raise DesktopError("供应商拒绝授权，请检查 API Key 和模型权限。", 502)
        if method == "GET" and response.status in (404, 405):
            raise DesktopError("服务未提供模型列表，可手动填写模型 ID 并验证。", 422)
        if response.status != 200:
            raise DesktopError(
                f"模型服务返回 HTTP {response.status}，请检查服务地址和模型权限。", 502
            )
        raw = response.read(2_097_153)
        if len(raw) > 2_097_152:
            raise DesktopError("供应商返回的数据过长。", 502)
        return json.loads(raw)
    except (OSError, HTTPException, ValueError):
        raise DesktopError(
            "无法读取模型服务的响应，请检查服务地址与网络。", 502
        ) from None
    finally:
        client.close()


def discover(connection):
    from app.services.model_catalog import MODEL_ID

    native = connection.vendor == "anthropic"
    models = set()
    cursor = ""
    for _ in range(20):
        path = (
            "/v1/models?"
            + urlencode({"limit": 100, **({"after_id": cursor} if cursor else {})})
            if native
            else "/models"
        )
        page = provider_json(connection, "GET", path, timeout=15)
        if not isinstance(page, dict) or not isinstance(page.get("data"), list):
            raise DesktopError("服务未返回模型列表，可手动填写模型 ID 并验证。", 422)
        for item in page["data"]:
            model = item.get("id") if isinstance(item, dict) else None
            if isinstance(model, str) and MODEL_ID.fullmatch(model):
                models.add(model)
        if not native or not page.get("has_more") or len(models) >= 2000:
            break
        next_id = page.get("last_id")
        if (
            not isinstance(next_id, str)
            or not MODEL_ID.fullmatch(next_id)
            or next_id == cursor
        ):
            break
        cursor = next_id
    return {"models": sorted(models)[:2000]}


def _api(prompt, schema, options, connection):
    instruction = "请只返回一个满足以下 JSON Schema 的 JSON 对象。\n" + json.dumps(
        schema, ensure_ascii=False
    )
    payload = {
        "model": options.model,
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
    }
    if options.effort:
        payload["reasoning_effort"] = options.effort
    result = provider_json(connection, "POST", "/chat/completions", payload)
    content = result["choices"][0]["message"]["content"]
    return json.loads(content)


def _matches(value, schema: dict) -> bool:
    if schema["type"] == "object":
        fields = schema["properties"]
        return (
            isinstance(value, dict)
            and value.keys() == fields.keys()
            and all(_matches(value[k], rule) for k, rule in fields.items())
        )
    if schema["type"] == "array":
        return isinstance(value, list) and all(
            _matches(item, schema["items"]) for item in value
        )
    return isinstance(value, str) and ("enum" not in schema or value in schema["enum"])


def _exchange(python, backend, request, tools, timeout):
    # Line-delimited JSON keeps DB connections, repository capabilities and
    # proposal ownership in the host. Credentials never enter process arguments.
    with subprocess.Popen(
        [str(python), "-m", "app.services.deerflow_worker"],
        cwd=backend,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        start_new_session=True,
        env={
            **os.environ,
            "LANGCHAIN_TRACING_V2": "false",
            "LANGSMITH_TRACING": "false",
        },
    ) as worker:

        def stop():
            try:
                os.killpg(worker.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        timer = Timer(timeout, stop)
        timer.start()
        try:
            packet = request
            while True:
                worker.stdin.write(json.dumps(packet) + "\n")
                worker.stdin.flush()
                line = worker.stdout.readline()
                if not line:
                    if time.monotonic() >= _deadline.get():
                        raise TimeoutError
                    raise DesktopError(
                        "DeerFlow SDK 运行中断，请检查本机运行环境。", 503
                    )
                response = json.loads(line)
                if "call" not in response:
                    return response
                if not tools:
                    raise DesktopError("此任务未注册工具。", 403)
                packet = {
                    "observation": tools.dispatch(
                        response["call"], response.get("argument")
                    )
                }
        finally:
            timer.cancel()
            stop()


def structured(
    prompt: str,
    properties: dict,
    *,
    role: agent_settings.Scope = "workbench",
    connection: agent_settings.Connection | None = None,
    tools: Toolset | None = None,
) -> dict:
    connection = connection or agent_settings.load()
    options = connection.options(role)
    if options.instructions:
        prompt = (
            "用户为此 Agent 设置的工作偏好（遵循页面技能、工具范围与输出格式）：\n"
            + options.instructions
            + "\n\n"
            + prompt
        )
    parent_deadline = _deadline.get()
    if parent_deadline is None and not LIMIT.acquire(blocking=False):
        raise DesktopError("其他 Agent 请求正在处理，请稍后重试。", 429)
    deadline = parent_deadline or time.monotonic() + (440 if tools else 170)
    token = _deadline.set(deadline)
    try:
        schema = object_schema(properties)
        backend = Path(__file__).resolve().parents[2]
        python = Path(
            os.environ.get("DEVDOCK_DEERFLOW_PYTHON")
            or (
                sys.executable
                if find_spec("deerflow")
                else backend.parents[1] / "deer-flow/backend/.venv/bin/python"
            )
        )
        if not python.is_file():
            raise DesktopError(
                "找不到 DeerFlow 运行环境，请设置 DEVDOCK_DEERFLOW_PYTHON。", 503
            )
        fields = connection.model_dump(exclude={"api_key"})
        if connection.api_key:
            fields["api_key"] = connection.api_key.get_secret_value()
        request = {
            "connection": fields,
            "role": role,
            "prompt": prompt,
            "schema": schema,
            "tools": tools.descriptions() if tools else {},
            "tool_limit": max(0, tools.limit - len(tools.calls)) if tools else 0,
        }
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        agent_progress.note("等待模型响应")
        response = _exchange(python, backend, request, tools, remaining)
        if response.get("budget_exceeded"):
            raise ToolBudgetExceeded()
        if "error" in response:
            raise DesktopError(response["error"], response["status"])
        data = response["data"]
        if not _matches(data, schema):
            raise DesktopError("模型回复不符合工具需要的 JSON 格式。", 502)
        return data
    except (subprocess.TimeoutExpired, TimeoutError):
        raise DesktopError("Agent 响应超时，请重试。", 504) from None
    except (OSError, HTTPException):
        raise DesktopError("无法连接模型服务，请检查 Agent 配置和网络。", 502) from None
    except (ValueError, TypeError, IndexError, KeyError):
        raise DesktopError(
            "无法读取模型的 JSON 回复，请检查模型是否支持结构化输出。", 502
        ) from None
    finally:
        _deadline.reset(token)
        if parent_deadline is None:
            LIMIT.release()
