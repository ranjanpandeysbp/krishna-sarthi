"""Client for the Chat Platform API (/health, /v1/run, /v1/stream).

The OpenAPI file leaves every response body undefined, so all assumptions about
response shapes live in this file: `_structured` and `_event_text`.
"""
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from .config import Settings


class ChatAPIError(Exception):
    """The API failed. `status` is None when it could not be reached."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class ChatAPI:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.s = settings
        self.http = httpx.AsyncClient(
            base_url=settings.chat_api_base_url,
            headers={"Authorization": f"Bearer {settings.chat_api_token.get_secret_value()}"},
            timeout=httpx.Timeout(settings.chat_timeout_s + 10, connect=10),
            transport=transport,
        )

    async def close(self) -> None:
        await self.http.aclose()

    def _body(self, prompt: str, system: str, **extra: Any) -> dict[str, Any]:
        """A RunRequest. Visitors are strangers, so it gives Claude no tools and no MCP servers."""
        body = {
            "prompt": prompt,
            "system_prompt": system,
            "model": self.s.chat_model,
            "timeout_s": self.s.chat_timeout_s,
            "tools": "none",
            "allowed_tools": [],
            "mcp_servers": [],
            "permission_mode": "dontAsk",
            "trust_project": False,
            "persist_session": False,
            **extra,
        }
        if self.s.chat_max_budget_usd:
            body["max_budget_usd"] = self.s.chat_max_budget_usd
        return body

    async def get(self, path: str) -> Any:
        try:
            r = await self.http.get(path)
        except httpx.HTTPError as e:
            raise ChatAPIError(f"Cannot reach the API: {type(e).__name__}") from e
        _check(r.status_code, r.text)
        return r.json()

    async def run_json(self, prompt: str, system: str, schema: dict[str, Any]) -> dict[str, Any]:
        """POST /v1/run with json_schema; returns the structured output."""
        try:
            r = await self.http.post("/v1/run", json=self._body(prompt, system, json_schema=schema))
        except httpx.HTTPError as e:
            raise ChatAPIError(f"Cannot reach the API: {type(e).__name__}") from e
        _check(r.status_code, r.text)
        try:
            return _structured(r.json())
        except ValueError as e:
            raise ChatAPIError(f"Unexpected /v1/run response: {r.text[:300]}") from e

    async def stream(self, prompt: str, system: str) -> AsyncIterator[str]:
        """POST /v1/stream; yields pieces of the answer as they arrive."""
        seen = False
        try:
            async with self.http.stream(
                "POST", "/v1/stream", json=self._body(prompt, system, raw_events=True)
            ) as r:
                if r.status_code >= 400:
                    _check(r.status_code, (await r.aread()).decode(errors="replace"))
                async for line in r.aiter_lines():
                    # Accept both server-sent events ("data: {...}") and one JSON object per line.
                    line = line.strip().removeprefix("data:").strip()
                    if not line.startswith("{"):
                        continue
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    kind, text = _event_text(event)
                    # Whole messages repeat what the deltas already said.
                    if text and (kind == "delta" or not seen):
                        seen = True
                        yield text
        except httpx.HTTPError as e:
            raise ChatAPIError(f"The API connection failed: {type(e).__name__}") from e
        if not seen:
            raise ChatAPIError("The API stream held no text")


def _check(status: int, body: str) -> None:
    if status >= 400:
        raise ChatAPIError(f"API returned {status}: {body[:300]}", status)


def _structured(data: Any) -> dict[str, Any]:
    """Find the structured output in a /v1/run response."""
    if not isinstance(data, dict):
        raise ValueError("not an object")
    if data.get("is_error"):
        raise ValueError("the run reported an error")
    if isinstance(data.get("structured_output"), dict):
        return data["structured_output"]
    text = data.get("result")
    if isinstance(text, dict):
        return _structured(text) if "structured_output" in text else text
    if isinstance(text, str) and "{" in text:
        found = json.loads(text[text.index("{") : text.rindex("}") + 1])
        if isinstance(found, dict):
            return found
    raise ValueError("no structured output")


def _event_text(e: dict[str, Any]) -> tuple[str, str]:
    """Return ("delta" | "whole" | "", text) for one stream event.

    raw_events=True passes on Claude Code's stream-json events.
    """
    kind = e.get("type")
    if kind == "stream_event":
        delta = (e.get("event") or {}).get("delta") or {}
        return ("delta", delta.get("text") or "") if delta.get("type") == "text_delta" else ("", "")
    if kind == "assistant":
        parts = (e.get("message") or {}).get("content") or []
        return "whole", "".join(p.get("text", "") for p in parts if p.get("type") == "text")
    if kind == "result":
        if e.get("is_error"):
            raise ChatAPIError(f"The run failed: {str(e.get('result') or e.get('subtype'))[:300]}")
        return "whole", e["result"] if isinstance(e.get("result"), str) else ""
    if kind == "error" or "error" in e:
        raise ChatAPIError(f"The stream reported an error: {str(e)[:300]}")
    if kind in ("text", "delta") and isinstance(e.get("text"), str):
        return "delta", e["text"]
    return "", ""
