import json

from chromadb.errors import InvalidCollectionException
from langchain_core.tools import tool
from langchain_openai import OpenAIEmbeddings
from openai import OpenAIError

from app.agent.gemini import GeminiProviderError, gemini_embed_query
from app.config import get_settings
from app.rag.client import get_chroma_client


async def search_policies(query: str, limit: int = 4) -> dict[str, object]:
    settings = get_settings()
    client = get_chroma_client(settings)
    try:
        if settings.openai_api_key:
            collection = client.get_collection(settings.chroma_collection)
            if collection.count() == 0:
                raise InvalidCollectionException("OpenAI policy collection is empty")
            embeddings = OpenAIEmbeddings(
                model="text-embedding-3-small",
                api_key=settings.openai_api_key,
            )
            vector = await embeddings.aembed_query(query)
        else:
            raise InvalidCollectionException("OpenAI provider is not configured")
    except (OpenAIError, InvalidCollectionException):
        collection = client.get_collection(settings.chroma_collection_gemini)
        vector = await gemini_embed_query(settings, query)
    result = collection.query(query_embeddings=[vector], n_results=limit)
    chunks = []
    for index, document in enumerate(result["documents"][0]):
        metadata = result["metadatas"][0][index]
        chunks.append(
            {
                "text": document,
                "source_file": metadata["source_file"],
                "section_title": metadata["section_title"],
                "chunk_id": metadata["chunk_id"],
            }
        )
    return {"chunks": chunks, "sources": [
        {"source_file": c["source_file"], "section_title": c["section_title"], "chunk_id": c["chunk_id"]}
        for c in chunks
    ]}


@tool
async def rag_policy_search(query: str) -> str:
    """Search Northstar HR and IT policy documents and return citations."""
    return json.dumps(await search_policies(query), default=str)

