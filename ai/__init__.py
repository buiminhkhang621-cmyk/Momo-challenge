"""FlowOps AI - module AI (Member A).

AI chi tra ve JSON de xuat. Khong ghi database, khong tu doi trang thai, khong tu gui email.
"""

__all__ = ["FlowOpsAIEngine", "get_ai_config"]


def __getattr__(name):  # lazy import de `import ai` luon nhe va khong loi khi thieu thu vien
    if name == "FlowOpsAIEngine":
        from ai.engine import FlowOpsAIEngine

        return FlowOpsAIEngine
    if name == "get_ai_config":
        from ai.config import get_ai_config

        return get_ai_config
    raise AttributeError(name)
