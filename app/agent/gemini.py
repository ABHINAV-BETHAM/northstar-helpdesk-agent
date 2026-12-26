import json
import base64
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.config import Settings


GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiProviderError(RuntimeError):
    """A Gemini request could not be completed."""


@dataclass
class GeminiResult:
    text: str
    tool_calls: list[dict[str, Any]]


def _clean_schema(value: Any) -> Any:
    if isinstance(value, list):
        return [_clean_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    cleaned = {}
    for key, item in value.items():
        if key in {"title", "$defs", "additionalProperties"}:
            continue
        cleaned[key] = _clean_schema(item)
    return cleaned


def _tool_declarations(tools: list[Any]) -> list[dict[str, Any]]:
    declarations = []
    for tool in tools:
        schema = {}
        if tool.args_schema is not None:
            schema = tool.args_schema.model_json_schema()
        parameters = _clean_schema(schema)
        if not parameters:
            parameters = {"type": "object", "properties": {}}
        declarations.append({
            "name": tool.name,
            "description": tool.description,
            "parameters": parameters,
        })
    return declarations


def _message_text(message: BaseMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    return json.dumps(message.content, ensure_ascii=False)


def _convert_messages(messages: list[BaseMessage]) -> tuple[str, list[dict[str, Any]]]:
    system_parts: list[dict[str, str]] = []
    contents: list[dict[str, Any]] = []
    for message in messages:
        if isinstance(message, SystemMessage):
            system_parts.append({"text": _message_text(message)})
            continue
        if isinstance(message, HumanMessage):
            contents.append({"role": "user", "parts": [{"text": _message_text(message)}]})
            continue
        if isinstance(message, AIMessage):
            parts: list[dict[str, Any]] = []
            if message.tool_calls:
                for call in message.tool_calls:
                    function_call = {
                        "name": call["name"],
                        "args": call["args"],
                        "id": call.get("id", f"call-{uuid4()}"),
                    }
                    part = {"functionCall": function_call}
                    signature = message.additional_kwargs.get("thought_signature")
                    if signature:
                        part["thoughtSignature"] = signature
                    parts.append(part)
            elif message.content:
                parts.append({"text": _message_text(message)})
            contents.append({"role": "model", "parts": parts})
            continue
        if isinstance(message, ToolMessage):
            try:
                response = json.loads(_message_text(message))
            except json.JSONDecodeError:
                response = {"result": _message_text(message)}
            function_response = {
                "name": message.name or "tool",
                "response": response,
                "id": message.tool_call_id,
            }
            contents.append({
                "role": "user",
                "parts": [{"functionResponse": function_response}],
            })
            continue
        contents.append({"role": "user", "parts": [{"text": _message_text(message)}]})
    return "\n".join(part["text"] for part in system_parts), contents


async def gemini_generate(
    settings: Settings,
    *,
    messages: list[BaseMessage],
    tools: list[Any] | None = None,
    response_mime_type: str | None = None,
) -> GeminiResult:
    if not settings.gemini_api_key:
        raise GeminiProviderError("GEMINI_API_KEY is not configured")

    system_instruction, contents = _convert_messages(messages)
    body: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {
            "temperature": 0,
        },
    }
    if system_instruction:
        body["systemInstruction"] = {"parts": [{"text": system_instruction}]}
    if response_mime_type:
        body["generationConfig"]["responseMimeType"] = response_mime_type
    if tools:
        body["tools"] = [{"functionDeclarations": _tool_declarations(tools)}]
        body["toolConfig"] = {
            "functionCallingConfig": {"mode": "AUTO"}
        }

    url = f"{GEMINI_API_URL}/{settings.gemini_model}:generateContent"
    try:
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(url, params={"key": settings.gemini_api_key}, json=body)
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, json.JSONDecodeError, ValueError) as error:
        raise GeminiProviderError("Gemini request failed") from error

    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError) as error:
        raise GeminiProviderError("Gemini returned no candidates") from error

    text_parts = []
    tool_calls = []
    for part in parts:
        if "text" in part:
            text_parts.append(part["text"])
        if "functionCall" in part:
            call = part["functionCall"]
            tool_calls.append({
                "name": call["name"],
                "args": call.get("args", {}),
                "id": call.get("id", f"call-{uuid4()}"),
                "thought_signature": part.get("thoughtSignature"),
            })
    return GeminiResult(text="".join(text_parts), tool_calls=tool_calls)


async def gemini_generate_json(
    settings: Settings,
    *,
    system_prompt: str,
    user_prompt: str,
) -> dict[str, Any]:
    result = await gemini_generate(
        settings,
        messages=[
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ],
        response_mime_type="application/json",
    )
    try:
        parsed = json.loads(result.text)
    except json.JSONDecodeError as error:
        raise GeminiProviderError("Gemini returned invalid JSON") from error
    if not isinstance(parsed, dict):
        raise GeminiProviderError("Gemini JSON response must be an object")
    return parsed


async def gemini_transcribe(
    settings: Settings,
    *,
    audio: bytes,
    mime_type: str,
) -> str:
    if not settings.gemini_api_key:
        raise GeminiProviderError("GEMINI_API_KEY is not configured")
    body = {
        "contents": [{
            "role": "user",
            "parts": [
                {
                    "inline_data": {
                        "mime_type": mime_type,
                        "data": base64.b64encode(audio).decode("ascii"),
                    }
                },
                {
                    "text": (
                        "Transcribe the spoken words in this audio exactly. "
                        "Return only the transcript, without labels."
                    )
                },
            ],
        }],
        "generationConfig": {"temperature": 0},
    }
    url = f"{GEMINI_API_URL}/{settings.gemini_model}:generateContent"
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                url,
                params={"key": settings.gemini_api_key},
                json=body,
            )
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, json.JSONDecodeError, ValueError) as error:
        raise GeminiProviderError("Gemini transcription request failed") from error
    try:
        candidate = data["candidates"][0]
    except (KeyError, IndexError, TypeError) as error:
        raise GeminiProviderError("Gemini returned no transcription candidate") from error
    parts = candidate.get("content", {}).get("parts", [])
    return "".join(part.get("text", "") for part in parts).strip()


class GeminiChatProvider:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def ainvoke(
        self,
        messages: list[BaseMessage],
        tools: list[Any],
    ) -> AIMessage:
        result = await gemini_generate(
            self.settings,
            messages=messages,
            tools=tools,
        )
        if result.tool_calls:
            tool_calls = [
                {
                    "name": call["name"],
                    "args": call["args"],
                    "id": call["id"],
                    "type": "tool_call",
                }
                for call in result.tool_calls
            ]
            signature = result.tool_calls[0].get("thought_signature")
            additional_kwargs = {"thought_signature": signature} if signature else {}
            return AIMessage(
                content=result.text,
                tool_calls=tool_calls,
                additional_kwargs=additional_kwargs,
            )
        return AIMessage(content=result.text)


async def gemini_embed_query(settings: Settings, text: str) -> list[float]:
    vectors = await gemini_embed_documents(settings, [text])
    return vectors[0]


async def gemini_embed_documents(settings: Settings, texts: list[str]) -> list[list[float]]:
    if not settings.gemini_api_key:
        raise GeminiProviderError("GEMINI_API_KEY is not configured")
    if not texts:
        return []

    url = f"{GEMINI_API_URL}/gemini-embedding-001:batchEmbedContents"
    requests = [
        {
            "model": "models/gemini-embedding-001",
            "content": {"parts": [{"text": text}]},
            "outputDimensionality": 768,
        }
        for text in texts
    ]
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                url,
                params={"key": settings.gemini_api_key},
                json={"requests": requests},
            )
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, json.JSONDecodeError, ValueError) as error:
        raise GeminiProviderError("Gemini embedding request failed") from error

    try:
        return [item["values"] for item in data["embeddings"]]
    except (KeyError, TypeError) as error:
        raise GeminiProviderError("Gemini returned invalid embeddings") from error
