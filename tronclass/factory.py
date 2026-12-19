"""Compose the question-answering backend selected by the caller."""

from tronclass.config import Settings
from tronclass.contracts import AssistantBackend
from tronclass.system1 import System1Assistant
from tronclass.assistant import CourseAssistant


def create_backend(settings: Settings, name: str = "assistant", *, client=None, mcp_host=None) -> AssistantBackend:
    if settings.auto_thinking:
        from tronclass.thinking_policy import ThinkingBackend
        return ThinkingBackend(settings,name,client,mcp_host)
    if name == "system1":
        return System1Assistant(settings, client=client)
    if name in {"assistant", "system2"}:
        return CourseAssistant(settings, client=client, mcp_host=mcp_host)
    raise ValueError(f"尚未實作此 backend：{name}")
