"""Request-local capabilities. The host owns their implementations and audit trail."""

from collections.abc import Callable
from dataclasses import dataclass, field

from app.services import agent_progress, agent_trace
from app.services.errors import DesktopError, ToolBudgetExceeded


@dataclass
class Tool:
    description: str
    run: Callable[[str], object]
    max_chars: int = 2000


@dataclass
class Toolset:
    tools: dict[str, Tool]
    calls: list[dict] = field(default_factory=list)
    limit: int = 10

    def descriptions(self):
        return {name: tool.description for name, tool in self.tools.items()}

    def dispatch(self, name, argument):
        if len(self.calls) >= self.limit:
            raise ToolBudgetExceeded()
        if (
            name not in self.tools
            or not isinstance(argument, str)
            or len(argument) > self.tools[name].max_chars
        ):
            raise DesktopError("工具或参数不在本轮授权范围。", 403)
        record = {"tool": name, "ok": False}
        self.calls.append(record)
        agent_progress.note(f"调用工具 {name}")
        with agent_trace.span("tool", name) as step:
            return self._execute(name, argument, record, step)

    def _execute(self, name, argument, record, step):
        try:
            result = self.tools[name].run(argument)
        except DesktopError as exc:
            # The model can recover from a bad path, using another eligible file.
            step.update(
                ok=False, reason="denied" if exc.status == 403 else "tool_error"
            )
            agent_progress.note(f"{name} 返回错误")
            return {"error": str(exc)}
        detail = ""
        if name in {"read_file", "read_source", "page_requests", "trace_links"}:
            detail = " · " + argument.replace("\n", "、")[:240]
        agent_progress.note(f"{name} 已完成{detail}，等待模型继续")
        record["ok"] = not isinstance(result, dict) or result.get("ok", True)
        step["ok"] = record["ok"]
        if name == "run" and isinstance(result, dict):
            step["exit_code"] = result.get("exit")
            if result.get("timeout"):
                step["reason"] = "timeout"
        if name == "retrieve" and isinstance(result, list):
            step["count"] = len(result)
        return result
