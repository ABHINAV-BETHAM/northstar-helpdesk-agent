from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    query: str
    session_id: str
    blocked: bool
    block_reason: str
    guardrail_flags: list[str]
    redactions: list[str]
    sources: list[dict[str, str]]
    tool_trace: list[dict[str, Any]]
    answer: str
    route: Literal["agent", "blocked"]

