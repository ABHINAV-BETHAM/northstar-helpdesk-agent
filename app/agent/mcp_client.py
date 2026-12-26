import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from langchain_core.tools import StructuredTool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client
from pydantic import create_model

from app.config import get_settings


def _schema_model(name: str, schema: dict[str, object]) -> type:
    properties = schema.get("properties", {})
    required = set(schema.get("required", []))
    fields = {}
    for field_name, field_schema in properties.items():
        annotation = str
        if field_schema.get("type") == "integer":
            annotation = int
        elif field_schema.get("type") == "number":
            annotation = float
        elif field_schema.get("type") == "boolean":
            annotation = bool
        fields[field_name] = (annotation, ... if field_name in required else None)
    return create_model(f"{name}_args", **fields)


@asynccontextmanager
async def mcp_tools() -> AsyncIterator[list[StructuredTool]]:
    root = Path(__file__).resolve().parents[2]
    server = root / "mcp_server" / "postgres_server.py"
    settings = get_settings()
    server_env = get_default_environment()
    server_env.update({
        "POSTGRES_HOST": settings.postgres_host,
        "POSTGRES_PORT": str(settings.postgres_port),
        "POSTGRES_DB": settings.postgres_db,
        "POSTGRES_USER": settings.postgres_user,
        "POSTGRES_PASSWORD": settings.postgres_password,
    })
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(server)],
        cwd=str(root),
        env=server_env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()
            tools: list[StructuredTool] = []
            for definition in result.tools:
                async def invoke(_session=session, _name=definition.name, **kwargs):
                    response = await _session.call_tool(_name, kwargs)
                    if getattr(response, "isError", False):
                        raise RuntimeError(
                            "MCP tool "
                            + _name
                            + " failed: "
                            + json.dumps(
                                [item.text for item in response.content if hasattr(item, "text")]
                            )
                        )
                    return json.dumps(
                        [item.text for item in response.content if hasattr(item, "text")],
                        default=str,
                    )

                tools.append(
                    StructuredTool.from_function(
                        coroutine=invoke,
                        name=definition.name,
                        description=definition.description or definition.name,
                        args_schema=_schema_model(definition.name, definition.inputSchema),
                    )
                )
            yield tools

