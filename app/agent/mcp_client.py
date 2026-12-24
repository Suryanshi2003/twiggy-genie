"""MCP client used by the Genie agent: calls our own /mcp endpoint with the user's bearer token."""

import json
import logging
from typing import Any

import httpx2
from mcp.client import Client

logger = logging.getLogger("twiggy.agent.mcp")


class BearerAuth(httpx2.Auth):
    def __init__(self, token: str):
        self.token = token

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


class McpToolClient:
    """One MCP session per chat turn, authenticated as the user."""

    def __init__(self, url: str, token: str):
        self.url = url
        self.token = token
        self._client: Client | None = None
        self._tools: list = []
        self._names: set[str] = set()

    async def __aenter__(self) -> "McpToolClient":
        self._client = Client(self.url, auth=BearerAuth(self.token))
        await self._client.__aenter__()
        listed = await self._client.list_tools()
        self._tools = list(listed.tools)
        self._names = {t.name for t in self._tools}
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        if self._client is not None:
            await self._client.__aexit__(exc_type, exc, tb)
        self._client = None
        return False

    @property
    def tool_names(self) -> list[str]:
        return sorted(self._names)

    def openai_tools(self) -> list[dict]:
        out = []
        for tool in self._tools:
            schema = dict(tool.input_schema or {"type": "object", "properties": {}})
            schema.pop("$schema", None)
            out.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": (tool.description or "").strip()[:1024],
                        "parameters": schema,
                    },
                }
            )
        return out

    async def call_tool(self, name: str, arguments: dict | None) -> tuple[bool, Any, str]:
        """Returns (ok, structured_data, error_text). Never raises for tool failures."""
        if name not in self._names:
            return False, None, f"UNKNOWN_TOOL: No tool named {name!r}. Available tools: {', '.join(self.tool_names)}."
        if self._client is None:
            return False, None, "MCP_NOT_CONNECTED: The tool session is closed."
        try:
            result = await self._client.call_tool(name, arguments or {})
        except Exception as exc:  # protocol/transport failure
            logger.warning("MCP call_tool %s failed: %s", name, exc)
            return False, None, f"TOOL_CALL_FAILED: {type(exc).__name__}: {exc}"
        if getattr(result, "is_error", False):
            text = ""
            try:
                text = result.content[0].text if result.content else ""
            except Exception:
                text = str(result)
            return False, None, text or "TOOL_ERROR"
        data = getattr(result, "structured_content", None)
        if data is None:
            try:
                data = json.loads(result.content[0].text) if result.content else None
            except Exception:
                data = None
        return True, data, ""


def parse_tool_error(name: str, text: str) -> tuple[str, str]:
    """Turn 'Error executing tool X: CODE: message' into (CODE, message)."""
    t = (text or "").strip()
    prefix = f"Error executing tool {name}: "
    if t.startswith(prefix):
        t = t[len(prefix) :]
    elif t.startswith("Error executing tool"):
        parts = t.split(": ", 1)
        if len(parts) == 2:
            t = parts[1]
    if ": " in t:
        code, msg = t.split(": ", 1)
        if code and " " not in code and code.upper() == code:
            return code, msg.strip()
    return "TOOL_ERROR", t or "The tool call failed."
