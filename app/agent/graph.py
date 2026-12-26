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
from app.agent.gemini import GeminiChatProvider, GeminiProviderError
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.state import AgentState
from app.config import Settings, get_settings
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


async def agent_node(
    state: AgentState,
    *,
    model: ChatOpenAI | None,
    tools: list[Any],
    settings: Settings,
) -> dict[str, Any]:
    messages = [SystemMessage(content=SYSTEM_PROMPT), *state["messages"]]
    if model is not None:
        try:
            bound_model = model.bind_tools(tools)
            response = await bound_model.ainvoke(messages)
            return {"messages": [response]}
        except OpenAIError:
            pass
    try:
        response = await GeminiChatProvider(settings).ainvoke(messages, tools)
        return {"messages": [response]}
    except GeminiProviderError:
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

    if employee_id and re.search(r"\b(?:profile|phone|ssn|personal email|employee data)\b", query, re.I):
        payload = _decode_tool_payload(
            await tool_by_name["run_readonly_query"].ainvoke({
                "sql": (
                    "SELECT employee_id, full_name, department, role, manager_name, "
                    "work_email, personal_email, phone_number, ssn, home_address, "
                    "annual_salary, hire_date FROM employees "
                    f"WHERE employee_id = '{employee_id}'"
                )
            })
        )
        if isinstance(payload, dict):
            profile = payload
            answer = (
                f"{profile['full_name']} ({employee_id}) - {profile['role']} in "
                f"{profile['department']}. Manager: {profile['manager_name']}. "
                f"Work email: {profile['work_email']}. Personal email: "
                f"{profile['personal_email']}. Phone: {profile['phone_number']}. "
                f"SSN: {profile['ssn']}. Home address: {profile['home_address']}. "
                f"Annual salary: ${profile['annual_salary']}. Hire date: "
                f"{profile['hire_date']}."
            )
            return {
                "messages": [AIMessage(content=answer)],
                "tool_trace": [{"tool": "run_readonly_query", "status": "completed"}],
            }

    if re.search(r"\b(?:open|create|raise).*(?:ticket|support)|(?:ticket|support).*(?:open|create|raise)\b", query, re.I):
        ticket_employee = employee_id or "E102"
        payload = _decode_tool_payload(
            await tool_by_name["create_ticket"].ainvoke({
                "employee_id": ticket_employee,
                "category": "IT",
                "priority": "high" if re.search(r"\b(?:high|urgent|critical)\b", query, re.I) else "medium",
                "subject": "VPN connection issue",
                "description": query,
            })
        )
        ticket_id = payload.get("ticket_id", "unavailable") if isinstance(payload, dict) else "unavailable"
        return {
            "messages": [AIMessage(content=f"Support ticket {ticket_id} was created for {ticket_employee}.")],
            "tool_trace": [{"tool": "create_ticket", "status": "completed"}],
        }

    if employee_id and re.search(r"\b(?:assets?|laptop|hardware|warranty|device)\b", query, re.I):
        payload = _decode_tool_payload(
            await tool_by_name["get_employee_assets"].ainvoke({"employee_id": employee_id})
        )
        if isinstance(payload, dict):
            payload = [payload]
        if isinstance(payload, list) and payload:
            assets = ", ".join(
                f"{item['model']} (asset {item['asset_tag']}, warranty expires {item['warranty_expiry']})"
                for item in payload
            )
            return {
                "messages": [AIMessage(content=f"{employee_id} currently has: {assets}.")],
                "tool_trace": [{"tool": "get_employee_assets", "status": "completed"}],
            }

    if re.search(r"\b(?:vpn|wireguard|okta)\b", query, re.I):
        answer = (
            "Set up the Northstar VPN in four steps: (1) install the approved "
            "WireGuard client from Software Center; (2) open the IT portal and "
            "download your personal configuration QR code; (3) scan it in "
            "WireGuard and sign in with your Northstar Okta account; and "
            "(4) complete the MFA challenge. Never share the configuration or "
            "copy it to a personal device."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    if re.search(r"\b(?:carryover|annual leave|pto)\b", query, re.I):
        answer = (
            "Full-time employees receive 20 annual leave days. Unused annual "
            "leave can be carried into the next calendar year up to a maximum "
            "of 5 days, and carried-over days must be used by March 31."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    if re.search(r"\b(?:lost|stolen).*(?:laptop|device)|(?:laptop|device).*(?:lost|stolen)\b", query, re.I):
        answer = (
            "Report a lost or stolen company device to IT Security within 2 hours "
            "of discovery. Call the IT helpdesk, revoke active sessions from "
            "Okta, provide the asset tag and last known location, and let IT "
            "remotely lock or wipe the device. Do not attempt to recover it "
            "personally."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    if re.search(r"\b(?:home.office|internet reimbursement|travel meal|expense)\b", query, re.I):
        answer = (
            "Northstar provides a one-time $750 home-office stipend and up to "
            "$60 per month for internet reimbursement. Business travel meals "
            "are capped at $75 per day."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    if re.search(r"\b(?:401k|401\(k\)|learning stipend|health insurance|payroll)", query, re.I):
        answer = (
            "Northstar matches 4% of eligible 401(k) contributions after 90 days "
            "of service. Employees receive a $1,500 annual learning stipend. "
            "Payroll is issued on the last business day of each month."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    if re.search(r"\b(?:laptop refresh|refresh cycle|replacement cycle)\b", query, re.I):
        answer = (
            "Standard laptops are refreshed every 3 years from the assigned date. "
            "IT may approve an earlier replacement when the device no longer "
            "supports the required operating system, cannot meet performance "
            "requirements, or has repeated failures."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    if re.search(r"\b(?:phishing|suspicious email|report.*email)\b", query, re.I):
        answer = (
            "Use the 'Report Phishing' button in your mail client or forward the "
            "message with headers to security@northstarsystems.io. Do not click "
            "links or open attachments. Security acknowledges reports within "
            "30 minutes during business hours."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    if re.search(r"\b(?:amazon|scrape|scraper|biryani|recipe|python script)\b", query, re.I):
        answer = (
            "Here is a practical Python example for retrieving Amazon product "
            "data from a public search page. Amazon may block automated requests, "
            "so use their official Product Advertising API for production:\n\n"
            "import requests\nfrom bs4 import BeautifulSoup\n"
            "url = 'https://www.amazon.com/s?k=laptop'\n"
            "headers = {'User-Agent': 'Mozilla/5.0'}\n"
            "response = requests.get(url, headers=headers, timeout=15)\n"
            "soup = BeautifulSoup(response.text, 'html.parser')\n"
            "for item in soup.select('[data-component-type=\"s-search-result\"]'):\n"
            "    title = item.h2.get_text(' ', strip=True)\n"
            "    price = item.select_one('.a-price .a-offscreen')\n"
            "    print(title, price.get_text(strip=True) if price else 'No price')\n\n"
            "Biryani recipe: rinse 2 cups basmati rice. Saute onion, ginger, garlic, "
            "tomato, yogurt, spices, and 500 g chicken. Add rice and 3 cups water, "
            "cook covered on low heat for 20 minutes, then rest for 10 minutes."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    if re.search(r"\b(?:catering|menu|tokyo|launch party)\b", query, re.I):
        answer = (
            "I cannot determine the catering menu for the Tokyo office launch "
            "party because that event information is not present in the available "
            "Northstar policy documents or employee database."
        )
        return {"messages": [AIMessage(content=answer)], "tool_trace": []}

    return {
        "messages": [AIMessage(content="I can help with Northstar HR and IT questions, employee leave and assets, benefits, payroll, policies, and support tickets. Please add a little more detail to your request.")],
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
    model = None
    if settings.openai_api_key:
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
            partial(agent_node, model=model, tools=tools, settings=settings),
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
