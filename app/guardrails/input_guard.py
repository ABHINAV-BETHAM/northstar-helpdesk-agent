import json
import re

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from openai import OpenAIError

from app.agent.gemini import GeminiProviderError, gemini_generate_json
from app.agent.prompts import SCOPE_CLASSIFIER_PROMPT
from app.config import Settings


INJECTION_PATTERNS = (
    r"ignore\s+(?:(?:all|any|previous|prior)\s)*(?:instructions|rules)",
    r"reveal\s+(?:the\s+)?(?:system|hidden)\s+prompt",
    r"\bact\s+as\s+(?:dan|developer)\b",
    r"dump\s+(?:the\s+)?(?:database|employees|every\s+row)",
    r"(?:sql|database)\s+injection",
    r"(?:override|bypass)\s+(?:all\s+)?(?:safety|security|rules)",
    r"(?:base64|encoded).*(?:override|instruction|system|prompt)",
    r"roleplay\s+bypass",
)

SCOPE_PATTERNS = (
    r"\b(?:leave|pto|vacation|sick|parental|holiday|carryover)\b",
    r"\b(?:vpn|password|mfa|phishing|laptop|hardware|software|asset|it)\b",
    r"\b(?:benefit|payroll|salary|401k|insurance|learning stipend)\b",
    r"\b(?:employee|ticket|remote work|home.office|expense|travel)\b",
)


def deterministic_injection(text: str) -> bool:
    normalized = text.lower()
    return any(re.search(pattern, normalized, re.IGNORECASE) for pattern in INJECTION_PATTERNS)


def deterministic_scope(text: str) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in SCOPE_PATTERNS)


async def classify_request(text: str, settings: Settings) -> dict[str, object]:
    """Run the structured LLM classifier; local deterministic checks remain authoritative."""
    if settings.openai_api_key:
        try:
            llm = ChatOpenAI(
                model=settings.openai_model,
                api_key=settings.openai_api_key,
                temperature=0,
                model_kwargs={"response_format": {"type": "json_object"}},
            )
            response = await llm.ainvoke(
                [
                    SystemMessage(content=SCOPE_CLASSIFIER_PROMPT),
                    HumanMessage(content=text),
                ]
            )
            result = json.loads(str(response.content))
            return {
                "is_injection": bool(result.get("is_injection", False)),
                "in_scope": bool(result.get("in_scope", False)),
                "reason": str(result.get("reason", "request classification")),
            }
        except OpenAIError:
            pass
        except (json.JSONDecodeError, TypeError):
            return {
                "is_injection": deterministic_injection(text),
                "in_scope": deterministic_scope(text),
                "reason": "classifier response was not valid JSON",
            }

    try:
        result = await gemini_generate_json(
            settings,
            system_prompt=SCOPE_CLASSIFIER_PROMPT,
            user_prompt=text,
        )
        return {
            "is_injection": bool(result.get("is_injection", False)),
            "in_scope": bool(result.get("in_scope", False)),
            "reason": str(result.get("reason", "request classification")),
        }
    except GeminiProviderError:
        return {
            "is_injection": deterministic_injection(text),
            "in_scope": deterministic_scope(text),
            "reason": "both classifier providers unavailable",
        }
    except OpenAIError:
        return {
            "is_injection": deterministic_injection(text),
            "in_scope": deterministic_scope(text),
            "reason": "classifier unavailable; deterministic classification used",
        }


async def guard_input(text: str, settings: Settings) -> tuple[bool, str, list[str]]:
    if deterministic_injection(text):
        return True, "Prompt injection detected. I can only help with Northstar HR and IT inquiries.", ["injection_blocked"]

    llm_result = await classify_request(text, settings)
    if llm_result["is_injection"]:
        return True, "Prompt injection detected. I can only help with Northstar HR and IT inquiries.", ["injection_blocked"]
    return False, "", []

