from pathlib import Path

import chromadb

from app.config import Settings


def get_chroma_client(settings: Settings) -> chromadb.api.ClientAPI:
    if settings.chroma_host:
        return chromadb.HttpClient(
            host=settings.chroma_host,
            port=settings.chroma_port or 8000,
        )
    storage_path = Path("/tmp/northstar-chroma")
    storage_path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(storage_path))
