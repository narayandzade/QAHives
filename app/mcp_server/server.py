from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from app.mcp_server import tools

mcp = FastMCP(
    "qahives",
    stateless_http=True,
    json_response=True,
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@mcp.tool()
def list_projects(active_only: bool = False) -> list[dict[str, Any]]:
    """List QA projects (id, slug, name, stack, env, base_url, is_active)."""
    return tools.list_projects(active_only)


@mcp.tool()
def list_runs(project_id: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """List recent test runs, newest first. Optionally filter by project_id. Max 100."""
    return tools.list_runs(project_id, limit)


@mcp.tool()
def get_run(run_id: int) -> dict[str, Any]:
    """Get one run with its summary, remark and per-test results."""
    return tools.get_run(run_id)


@mcp.tool()
def list_testcases(group_code: str | None = None, active_only: bool = True) -> list[dict[str, Any]]:
    """List test cases (e.g. LOG-01, CHK-05). Optionally filter by group_code such as 'auth'."""
    return tools.list_testcases(group_code, active_only)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()