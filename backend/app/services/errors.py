class DesktopError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class ToolBudgetExceeded(DesktopError):
    """Local execution budget, distinct from upstream HTTP rate limiting."""

    def __init__(self):
        super().__init__("本轮工具调用已达上限，请缩小任务范围。", 429)
