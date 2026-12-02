"""Request-local capabilities. The host owns their implementations and audit trail."""

from collections.abc import Callable
from dataclasses import dataclass, field

from app.services.errors import DesktopError


@dataclass
class Tool:
    description: str
    run: Callable[[str], object]


@dataclass
class Toolset:
    tools: dict[str, Tool]
    calls: list[dict] = field(default_factory=list)

    def descriptions(self):
        return {name: tool.description for name, tool in self.tools.items()}

    def dispatch(self, name, argument):
        if len(self.calls) >= 10:
            raise DesktopError("本轮工具调用已达上限，请缩小任务范围。", 429)
        if (
            name not in self.tools
            or not isinstance(argument, str)
            or len(argument) > 2000
        ):
            raise DesktopError("工具或参数不在本轮授权范围。", 403)
        record = {"tool": name, "ok": False}
        self.calls.append(record)
        try:
            result = self.tools[name].run(argument)
        except DesktopError as exc:
            # The model can recover from a bad path, using another eligible file.
            return {"error": str(exc)}
        record["ok"] = True
        return result
