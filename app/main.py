from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from openai import OpenAIError
from pydantic import BaseModel

from app.agent.graph import invoke_agent
from app.rag.ingest import ingest_policies
from app.voice.pipeline import process_voice

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await ingest_policies()
    except OpenAIError as error:
        logger.warning("Policy ingestion unavailable without OpenAI access: %s", error)
    yield


app = FastAPI(title="Northstar Systems Helpdesk", lifespan=lifespan)


class ChatRequest(BaseModel):
    query: str
    session_id: str = "default"


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(Path(__file__).resolve().parents[1] / "frontend" / "index.html")


@app.get("/api/status")
async def status() -> dict[str, str]:
    return {"status": "ok", "service": "northstar-helpdesk"}


@app.post("/api/chat")
async def chat(request: ChatRequest) -> dict[str, Any]:
    if not request.query.strip():
        raise HTTPException(status_code=422, detail="query must not be empty")
    return await invoke_agent(request.query, request.session_id)


@app.post("/api/voice")
async def voice(
    file: UploadFile = File(...),
    session_id: str = Form("default"),
) -> dict[str, Any]:
    allowed = {".webm", ".wav", ".mp3", ".m4a"}
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in allowed:
        raise HTTPException(status_code=422, detail="audio file must be webm, wav, mp3, or m4a")
    audio = await file.read()
    if not audio:
        raise HTTPException(status_code=422, detail="audio file is empty")
    return await process_voice(audio, file.filename or f"audio{suffix}", session_id)

