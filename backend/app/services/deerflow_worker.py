"""One isolated embedded DeerFlow graph. The host supplies scoped tools/context."""

import json
import subprocess
import sys
from collections.abc import Callable
from threading import Lock
from uuid import uuid4

from deerflow.agents.factory import create_deerflow_agent
from deerflow.config.managed_models import ManagedModel
from deerflow.config.app_config import AppConfig
from deerflow.models import create_chat_model
from deerflow.agents.middlewares.dangling_tool_call_middleware import (
    DanglingToolCallMiddleware,
)
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from langgraph.errors import GraphRecursionError
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr

from app.services import agent_model, agent_settings, agent_trace
from app.services.errors import DesktopError, ToolBudgetExceeded


class ModelEvents(BaseCallbackHandler):
    """Send only timings boundaries and provider-reported usage to the host."""

    def on_chat_model_start(self, serialized, messages, *, run_id, **kw):
        print(json.dumps({"model_event": "start", "id": str(run_id)}), flush=True)

    def on_llm_end(self, response, *, run_id, **kw):
        usage = None
        if response.generations and response.generations[0]:
            message = getattr(response.generations[0][0], "message", None)
            usage = agent_trace.token_counts(getattr(message, "usage_metadata", None))
        print(
            json.dumps({"model_event": "end", "id": str(run_id), "usage": usage}),
            flush=True,
        )

    def on_llm_error(self, error, *, run_id, **kw):
        print(json.dumps({"model_event": "error", "id": str(run_id)}), flush=True)


class DockModel(BaseChatModel):
    _complete: Callable = PrivateAttr()
    _remaining: int | None = PrivateAttr(default=None)

    @property
    def _llm_type(self):
        return "devdock-structured"

    def bind_tools(self, tools, **kwargs):
        # JSON-only transports emit the same AIMessage.tool_calls used by
        # native providers; LangGraph executes both through its tool node.
        return self.bind(available={tool.name: tool.description for tool in tools})

    def _generate(
        self, messages, stop=None, run_manager=None, available=None, **kwargs
    ):
        history = [
            {
                "role": msg.type,
                "content": msg.text,
                **(
                    {"tool_calls": msg.tool_calls}
                    if isinstance(msg, AIMessage) and msg.tool_calls
                    else {}
                ),
            }
            for msg in messages
        ]
        prompt = json.dumps(history, ensure_ascii=False)
        final = self._schema
        if available and self._remaining == 0:
            # Finish with the observations already received, without losing drafts.
            available = None
            prompt = (
                "本轮工具已用完。根据已有记录返回最终结果，注明未验证或未完成的部分。\n"
                + prompt
            )
        if available:
            call = agent_model.object_schema(
                {
                    "tool": {"type": "string", "enum": list(available)},
                    "argument": agent_model.TEXT,
                }
            )
            final = agent_model.object_schema(
                {
                    "step": {
                        "anyOf": [
                            call,
                            agent_model.object_schema({"final": self._schema}),
                        ]
                    }
                }
            )
            prompt = (
                "可用工具及其 argument 参数含义："
                + json.dumps(available, ensure_ascii=False)
                + "\n通过 step 发起工具调用，资料充足时返回 step.final。"
                + (
                    f"剩余 {self._remaining} 次工具调用。"
                    if self._remaining is not None
                    else ""
                )
                + "\n"
                + prompt
            )
        usage = {}
        answer = self._complete(prompt, final, usage)
        if available and "tool" in answer["step"]:
            if self._remaining is not None:
                self._remaining -= 1
            step = answer["step"]
            message = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": step["tool"],
                        "args": {"argument": step["argument"]},
                        "id": uuid4().hex,
                    }
                ],
            )
        else:
            message = AIMessage(
                content=json.dumps(
                    answer["step"]["final"] if available else answer, ensure_ascii=False
                )
            )
        if usage:
            message.usage_metadata = {**usage, "total_tokens": sum(usage.values())}
        return ChatResult(generations=[ChatGeneration(message=message)])

    _schema: dict = PrivateAttr()


def host_tools(descriptions):
    lock = Lock()

    def make(name, description):
        def invoke_tool(argument: str):
            with lock:
                print(json.dumps({"call": name, "argument": argument}), flush=True)
                response = json.loads(sys.stdin.readline())
                return json.dumps(response["observation"], ensure_ascii=False)

        return StructuredTool.from_function(
            invoke_tool, name=name, description=description
        )

    return [make(name, desc) for name, desc in descriptions.items()]


def invoke(request):
    connection = agent_settings.Connection.model_validate(request["connection"])
    role = request["role"]
    options = connection.options(role)
    schema = request["schema"]
    model = DockModel()
    model._schema = schema
    if role == "project":
        model._remaining = request.get("tool_limit")
    if connection.provider == "codex":
        raise DesktopError("Codex 请求应进入原生会话。", 400)
    if connection.vendor and connection.vendor != "openai-compatible":
        preset = ManagedModel(
            provider=connection.vendor, model=options.model, api_key=connection.api_key
        ).runtime_config()
        app_config = AppConfig.model_validate(
            {
                "models": [preset],
                "sandbox": {"use": "deerflow.sandbox.local:LocalSandboxProvider"},
            }
        )
        model = create_chat_model(
            name=preset.name,
            app_config=app_config,
            attach_tracing=False,
            model_overrides={"timeout": 145, "max_retries": 0},
        )
    else:
        model._complete = lambda prompt, shape, counts: agent_model._api(
            prompt, shape, options, connection, usage=counts
        )
    graph = create_deerflow_agent(
        model,
        tools=host_tools(request.get("tools", {})),
        middleware=[DanglingToolCallMiddleware()],
        name=f"devdock_{role}",
        system_prompt="遵循 DevDock 当前页面的工具范围。仅返回符合下列 schema 的 JSON 对象。\n"
        + json.dumps(schema, ensure_ascii=False),
    )
    result = graph.invoke(
        {"messages": [("user", request["prompt"])]},
        {
            "callbacks": [ModelEvents()],
            "recursion_limit": max(24, 2 * request.get("tool_limit", 10) + 4),
        },
    )
    return json.loads(result["messages"][-1].text)


if __name__ == "__main__":
    try:
        output = {"data": invoke(json.loads(sys.stdin.readline()))}
    except GraphRecursionError:
        output = {
            "error": str(ToolBudgetExceeded()),
            "status": 429,
            "budget_exceeded": True,
        }
    except DesktopError as exc:
        output = {"error": str(exc), "status": exc.status}
    except (subprocess.TimeoutExpired, TimeoutError):
        output = {"error": "模型响应超时，请重试或缩小分析范围。", "status": 504}
    except Exception:
        output = {
            "error": "DeerFlow 调用失败，请检查模型响应及本机运行环境。",
            "status": 502,
        }
    print(json.dumps(output, ensure_ascii=False))
