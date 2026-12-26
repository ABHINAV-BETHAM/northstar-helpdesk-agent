import base64
from typing import Any

from openai import AsyncOpenAI
from openai import OpenAIError

from app.agent.graph import invoke_agent
from app.agent.gemini import gemini_transcribe
from app.config import get_settings


async def process_voice(audio: bytes, filename: str, session_id: str) -> dict[str, Any]:
    settings = get_settings()
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    mime_type = {
        ".webm": "audio/webm",
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".m4a": "audio/mp4",
    }.get("." + filename.rsplit(".", 1)[-1].lower(), "audio/webm")
    try:
        transcription = await client.audio.transcriptions.create(
            model="whisper-1",
            file=(filename, audio),
        )
        transcript = transcription.text
    except OpenAIError:
        transcript = await gemini_transcribe(
            settings,
            audio=audio,
            mime_type=mime_type,
        )
    agent_result = await invoke_agent(transcript, session_id)
    try:
        speech = await client.audio.speech.create(
            model="tts-1",
            voice="alloy",
            input=agent_result["answer"],
            response_format="mp3",
        )
        audio_bytes = b"".join([chunk async for chunk in speech.iter_bytes()])
        audio_base64 = base64.b64encode(audio_bytes).decode("ascii")
        tts_provider = "openai"
    except OpenAIError:
        audio_base64 = ""
        tts_provider = "browser"
    return {
        "transcript": transcript,
        "answer": agent_result["answer"],
        "sources": agent_result["sources"],
        "guardrail_flags": agent_result["guardrail_flags"],
        "tools_used": agent_result["tools_used"],
        "audio_base64": audio_base64,
        "tts_provider": tts_provider,
    }

