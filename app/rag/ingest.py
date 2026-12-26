import asyncio
import re
from pathlib import Path

from langchain_openai import OpenAIEmbeddings
from openai import OpenAIError

from app.agent.gemini import GeminiProviderError, gemini_embed_documents
from app.config import get_settings
from app.rag.client import get_chroma_client


def _recursive_split(text: str, max_chars: int = 1400, overlap: int = 160) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            break_at = text.rfind("\n\n", start, end)
            if break_at <= start:
                break_at = text.rfind(". ", start, end)
            if break_at > start:
                end = break_at + 1
        pieces.append(text[start:end].strip())
        start = max(end - overlap, start + 1)
    return pieces


def parse_policy(path: Path) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    chunks: list[dict[str, str]] = []
    section = "Document overview"
    buffer: list[str] = []
    for line in text.splitlines():
        title_match = re.match(r"^#\s+(.+)$", line)
        match = re.match(r"^##\s+(.+)$", line)
        if title_match:
            section = title_match.group(1).strip()
        elif match:
            if buffer:
                chunks.append({"section_title": section, "text": "\n".join(buffer).strip()})
            section = match.group(1).strip()
            buffer = []
        elif line.strip():
            buffer.append(line)
    if buffer:
        chunks.append({"section_title": section, "text": "\n".join(buffer).strip()})
    parsed: list[dict[str, str]] = []
    index = 0
    for chunk in chunks:
        for piece in _recursive_split(chunk["text"]):
            parsed.append({
                "source_file": path.name,
                "section_title": chunk["section_title"],
                "chunk_id": f"{path.stem}-{index}",
                "text": piece,
            })
            index += 1
    return parsed


async def ingest_policies() -> int:
    settings = get_settings()
    client = get_chroma_client(settings)
    openai_collection = client.get_or_create_collection(settings.chroma_collection)
    if openai_collection.count():
        return openai_collection.count()
    policy_dir = Path(__file__).resolve().parents[2] / "data" / "policies"
    chunks = [
        chunk
        for path in sorted(policy_dir.glob("*.md"))
        for chunk in parse_policy(path)
    ]
    texts = [chunk["text"] for chunk in chunks]
    collection = openai_collection
    if settings.openai_api_key:
        try:
            embeddings = OpenAIEmbeddings(
                model="text-embedding-3-small",
                api_key=settings.openai_api_key,
            )
            vectors = await embeddings.aembed_documents(texts)
        except OpenAIError:
            collection = client.get_or_create_collection(settings.chroma_collection_gemini)
            if collection.count():
                return collection.count()
            vectors = await gemini_embed_documents(settings, texts)
    else:
        collection = client.get_or_create_collection(settings.chroma_collection_gemini)
        if collection.count():
            return collection.count()
        vectors = await gemini_embed_documents(settings, texts)

    collection.add(
        ids=[chunk["chunk_id"] for chunk in chunks],
        embeddings=vectors,
        documents=[chunk["text"] for chunk in chunks],
        metadatas=[
            {
                "source_file": chunk["source_file"],
                "section_title": chunk["section_title"],
                "chunk_id": chunk["chunk_id"],
            }
            for chunk in chunks
        ],
    )
    return len(chunks)


if __name__ == "__main__":
    print(asyncio.run(ingest_policies()))

