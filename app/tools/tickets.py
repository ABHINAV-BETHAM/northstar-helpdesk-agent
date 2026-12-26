import json
import os
from datetime import datetime, timezone

import asyncpg
import httpx
from langchain_core.tools import tool

from app.config import get_settings


async def _monday_create(subject: str, description: str, employee_id: str, priority: str) -> str | None:
    settings = get_settings()
    if not settings.monday_api_key or not settings.monday_board_id:
        return None
    mutation = """
    mutation CreateTicket($board: ID!, $item: String!, $columnValues: JSON!) {
      create_item(board_id: $board, item_name: $item, column_values: $columnValues) {
        id
      }
    }
    """
    values = json.dumps({
        "text": f"{employee_id} | {priority} | {description}",
    })
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            "https://api.monday.com/v2",
            headers={"Authorization": settings.monday_api_key, "Content-Type": "application/json"},
            json={"query": mutation, "variables": {"board": settings.monday_board_id, "item": subject, "columnValues": values}},
        )
        response.raise_for_status()
        data = response.json()
        item_id = data.get("data", {}).get("create_item", {}).get("id")
        return f"MONDAY-{item_id}" if item_id else None


async def _postgres_create(employee_id: str, category: str, priority: str, subject: str, description: str) -> str:
    settings = get_settings()
    connection = await asyncpg.connect(settings.postgres_dsn)
    try:
        row = await connection.fetchrow(
            "SELECT COALESCE(MAX(CAST(SUBSTRING(ticket_id FROM 5) AS INTEGER)), 1041) + 1 AS next_id "
            "FROM support_tickets"
        )
        ticket_id = f"TKT-{row['next_id']}"
        await connection.execute(
            "INSERT INTO support_tickets(ticket_id, employee_id, category, priority, subject, description, status, created_at) "
            "VALUES($1,$2,$3,$4,$5,$6,'open',$7)",
            ticket_id, employee_id.upper(), category, priority, subject, description, datetime.now(timezone.utc),
        )
        return ticket_id
    finally:
        await connection.close()


@tool
async def create_ticket(employee_id: str, category: str, priority: str, subject: str, description: str) -> str:
    """Create a support ticket in monday.com, or in PostgreSQL when monday.com is not configured."""
    monday_id = await _monday_create(subject, description, employee_id, priority)
    ticket_id = monday_id or await _postgres_create(employee_id, category, priority, subject, description)
    return json.dumps({"ticket_id": ticket_id, "status": "open", "backend": "monday" if monday_id else "postgres"})
