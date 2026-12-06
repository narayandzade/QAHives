from __future__ import annotations

import hmac
import os

from dotenv import load_dotenv
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.mcp_server.server import mcp

load_dotenv()

DEFAULT_TOKEN = "qahives_sk_9fK7mQ2xV8nR5pL3wT6yH1cD4jB0zA9uE7gN2vX5sP8kM3rQ6tY1wF4hJ9cL0aE7uN2bX5kP8rM3vQ6tY1wH4fS9jC0dG7zB2nV5xK8pR3mT6qW1y"


class BearerAuth:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        expected = (os.environ.get("QA_MCP_TOKEN") or DEFAULT_TOKEN).strip()
        headers = dict(scope.get("headers") or [])
        header = headers.get(b"authorization", b"").decode("latin-1")
        given = header[7:].strip() if header.lower().startswith("bearer ") else ""

        if not expected or not hmac.compare_digest(given.encode(), expected.encode()):
            response = JSONResponse(
                {"error": "unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


mcp_app: ASGIApp = BearerAuth(mcp.streamable_http_app())
session_manager = mcp.session_manager