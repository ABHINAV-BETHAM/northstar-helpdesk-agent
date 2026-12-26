import os
import re

import asyncpg
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("northstar-postgres")


def database_dsn() -> str:
    host = os.getenv("POSTGRES_HOST", "postgres")
    port = os.getenv("POSTGRES_PORT", "5432")
    database = os.getenv("POSTGRES_DB", "northstar")
    user = os.getenv("POSTGRES_USER", "northstar")
    password = os.getenv("POSTGRES_PASSWORD", "northstar")
    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


async def fetch(query: str, *args: object) -> list[dict[str, object]]:
    connection = await asyncpg.connect(database_dsn())
    try:
        rows = await connection.fetch(query, *args)
        return [dict(row) for row in rows]
    finally:
        await connection.close()


@mcp.tool()
async def get_leave_balance(employee_id: str) -> list[dict[str, object]]:
    """Get annual and sick leave balances for an employee."""
    return await fetch(
        "SELECT employee_id, annual_leave_total, annual_leave_used, "
        "annual_leave_remaining, sick_leave_remaining, carryover_days "
        "FROM leave_balances WHERE employee_id = $1",
        employee_id.upper(),
    )


@mcp.tool()
async def get_employee_overview(employee_id: str) -> list[dict[str, object]]:
    """Get a non-sensitive employee overview."""
    return await fetch(
        "SELECT employee_id, full_name, department, role, manager_name, "
        "work_email, hire_date FROM employees WHERE employee_id = $1",
        employee_id.upper(),
    )


@mcp.tool()
async def get_employee_assets(employee_id: str) -> list[dict[str, object]]:
    """Get company assets assigned to an employee."""
    return await fetch(
        "SELECT asset_tag, device_type, model, serial_number, assigned_date, "
        "warranty_expiry FROM it_assets WHERE employee_id = $1",
        employee_id.upper(),
    )


@mcp.tool()
async def get_employee_tickets(employee_id: str) -> list[dict[str, object]]:
    """Get support tickets for an employee."""
    return await fetch(
        "SELECT ticket_id, category, priority, subject, description, status, "
        "created_at FROM support_tickets WHERE employee_id = $1 ORDER BY created_at DESC",
        employee_id.upper(),
    )


def validate_readonly_query(sql: str) -> None:
    normalized = sql.strip()
    if not re.match(r"(?i)^select\b", normalized):
        raise ValueError("Only SELECT queries are allowed")
    if ";" in normalized:
        raise ValueError("Semicolons are not allowed")
    forbidden = r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|CALL|EXECUTE)\b"
    if re.search(forbidden, normalized, re.IGNORECASE):
        raise ValueError("Query contains a forbidden SQL keyword")


@mcp.tool()
async def run_readonly_query(sql: str) -> list[dict[str, object]]:
    """Execute a validated SELECT inside a PostgreSQL read-only transaction."""
    validate_readonly_query(sql)
    connection = await asyncpg.connect(database_dsn())
    try:
        await connection.execute("BEGIN READ ONLY")
        rows = await connection.fetch(sql)
        await connection.execute("COMMIT")
        return [dict(row) for row in rows]
    except Exception:
        await connection.execute("ROLLBACK")
        raise
    finally:
        await connection.close()


if __name__ == "__main__":
    mcp.run(transport="stdio")

