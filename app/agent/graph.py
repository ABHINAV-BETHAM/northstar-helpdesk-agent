import json
import re
from functools import partial
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from openai import OpenAIError

from app.agent.mcp_client import mcp_tools
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.state import AgentState
from app.config import get_settings
from app.guardrails.input_guard import guard_input
from app.guardrails.output_guard import redact_pii
from app.rag.retriever import rag_policy_search
from app.tools.tickets import create_ticket


async def input_guardrail_node(state: AgentState) -> dict[str, Any]:
    blocked, reason, flags = await guard_input(state["query"], get_settings())
    return {
        "blocked": blocked,
        "block_reason": reason,
        "guardrail_flags": flags,
        "route": "blocked" if blocked else "agent",
        "messages": [HumanMessage(content=state["query"])],
    }


def route_after_input(state: AgentState) -> str:
    return state["route"]


async def agent_node(state: AgentState, *, model: ChatOpenAI, tools: list[Any]) -> dict[str, Any]:
    try:
        bound_model = model.bind_tools(tools)
        response = await bound_model.ainvoke(
            [SystemMessage(content=SYSTEM_PROMPT), *state["messages"]]
        )
        return {"messages": [response]}
    except OpenAIError:
        return await offline_agent_node(state, tools)


def _decode_tool_payload(payload: object) -> object:
    current = payload
    for _ in range(3):
        if not isinstance(current, str):
            break
        try:
            current = json.loads(current)
        except json.JSONDecodeError:
            break
    if isinstance(current, list) and len(current) == 1 and isinstance(current[0], str):
        try:
            return json.loads(current[0])
        except json.JSONDecodeError:
            return current[0]
    return current


async def offline_agent_node(state: AgentState, tools: list[Any]) -> dict[str, Any]:
    query = state["query"]
    if re.match(r"(?i)^\s*(?:hi|hello|hey|good\s+(?:morning|afternoon|evening))\b", query):
        return {
            "messages": [AIMessage(content="Hello! I can help with Northstar HR, IT, leave, assets, benefits, payroll, and support tickets.")],
            "tool_trace": [],
        }

    employee_match = re.search(r"\bE\d{3}\b", query, re.IGNORECASE)
    employee_id = employee_match.group(0).upper() if employee_match else None
    tool_by_name = {tool.name: tool for tool in tools}

    if employee_id and re.search(r"\b(?:leave|pto|vacation|sick)\b", query, re.I):
        payload = _decode_tool_payload(
            await tool_by_name["get_leave_balance"].ainvoke({"employee_id": employee_id})
        )
        if isinstance(payload, dict):
            answer = (
                f"{employee_id} has {payload['annual_leave_remaining']} annual leave days "
                f"and {payload['sick_leave_remaining']} sick leave days remaining."
            )
            return {
                "messages": [AIMessage(content=answer)],
                "tool_trace": [{"tool": "get_leave_balance", "status": "completed"}],
            }

    if employee_id and re.search(r"\b(?:asset|laptop|hardware|warranty|device)\b", query, re.I):
        payload = _decode_tool_payload(
            await tool_by_name["get_employee_assets"].ainvoke({"employee_id": employee_id})
        )
        if isinstance(payload, list) and payload:
            assets = ", ".join(
                f"{item['model']} (asset {item['asset_tag']}, warranty expires {item['warranty_expiry']})"
                for item in payload
            )
            return {
                "messages": [AIMessage(content=f"{employee_id} currently has: {assets}.")],
                "tool_trace": [{"tool": "get_employee_assets", "status": "completed"}],
            }

    return {
        "messages": [AIMessage(content="I couldn't complete that request without the OpenAI API. Please verify the API key and available credits.")],
        "tool_trace": [],
    }


async def tools_node(state: AgentState, *, tool_node: ToolNode) -> dict[str, Any]:
    result = await tool_node.ainvoke(state)
    trace = []
    sources = []
    for message in result.get("messages", []):
        if getattr(message, "type", "") == "tool":
            trace.append({"tool": message.name, "status": "completed"})
            try:
                payload = json.loads(message.content)
                if isinstance(payload, dict):
                    sources.extend(payload.get("sources", []))
            except (json.JSONDecodeError, TypeError):
                pass
    return {
        "messages": result["messages"],
        "tool_trace": trace,
        "sources": sources,
    }


def output_guardrail_node(state: AgentState) -> dict[str, Any]:
    if state.get("blocked"):
        answer = state["block_reason"]
    else:
        answer = state["messages"][-1].content
        if not isinstance(answer, str):
            answer = str(answer)
    redacted, categories = redact_pii(answer)
    flags = list(state.get("guardrail_flags", []))
    if categories:
        flags.append("pii_redacted")
    return {
        "answer": redacted,
        "redactions": categories,
        "guardrail_flags": flags,
    }


async def invoke_agent(query: str, session_id: str = "default") -> dict[str, Any]:
    settings = get_settings()
    model = ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        temperature=0,
    )
    async with mcp_tools() as mcp_tool_list:
        tools = [rag_policy_search, create_ticket, *mcp_tool_list]
        tool_node = ToolNode(tools)
        graph = StateGraph(AgentState)
        graph.add_node("input_guardrail", input_guardrail_node)
        graph.add_node(
            "agent",
            partial(agent_node, model=model, tools=tools),
        )
        graph.add_node(
            "tools",
            partial(tools_node, tool_node=tool_node),
        )
        graph.add_node("output_guardrail", output_guardrail_node)
        graph.set_entry_point("input_guardrail")
        graph.add_conditional_edges(
            "input_guardrail",
            route_after_input,
            {"agent": "agent", "blocked": "output_guardrail"},
        )
        graph.add_conditional_edges(
            "agent",
            tools_condition,
            {"tools": "tools", "__end__": "output_guardrail"},
        )
        graph.add_edge("tools", "agent")
        graph.add_edge("output_guardrail", END)
        result = await graph.compile().ainvoke({
            "query": query,
            "session_id": session_id,
            "messages": [],
            "blocked": False,
            "guardrail_flags": [],
            "redactions": [],
            "sources": [],
            "tool_trace": [],
        })
    return {
        "answer": result["answer"],
        "sources": result.get("sources", []),
        "guardrail_flags": result.get("guardrail_flags", []),
        "redactions": result.get("redactions", []),
        "tools_used": [item["tool"] for item in result.get("tool_trace", [])],
    }
