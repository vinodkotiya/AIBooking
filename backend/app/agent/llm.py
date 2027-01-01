"""Minimal Azure OpenAI chat-completions client (REST over httpx, no extra SDK).

Auth: ``api-key`` header when AZURE_OPENAI_API_KEY is set, otherwise a managed identity token.
"""
from __future__ import annotations

import logging
from typing import Any, Protocol

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

_SCOPE = "https://cognitiveservices.azure.com/.default"


class LlmError(Exception):
    """The language model call failed (network, auth, quota or content filter)."""


class Llm(Protocol):
    async def chat(self, messages: list[dict], tools: list[dict]) -> dict: ...


def is_configured(s: Settings) -> bool:
    return bool(s.azure_openai_endpoint.strip() and s.azure_openai_deployment.strip())


class AzureOpenAIChat:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._s = settings
        self._transport = transport
        self._credential: Any = None

    @property
    def is_v1(self) -> bool:
        """True for the OpenAI-compatible endpoint (``.../openai/v1``), as shown in Foundry."""
        return self._s.azure_openai_endpoint.rstrip("/").endswith("/openai/v1")

    @property
    def url(self) -> str:
        s = self._s
        base = s.azure_openai_endpoint.rstrip("/")
        if self.is_v1:
            return f"{base}/chat/completions"
        return f"{base}/openai/deployments/{s.azure_openai_deployment}/chat/completions"

    async def _headers(self) -> dict[str, str]:
        if self._s.azure_openai_api_key:
            if self.is_v1:
                return {"Authorization": f"Bearer {self._s.azure_openai_api_key}"}
            return {"api-key": self._s.azure_openai_api_key}
        if self._credential is None:
            from azure.identity.aio import DefaultAzureCredential

            self._credential = DefaultAzureCredential()
        token = await self._credential.get_token(_SCOPE)
        return {"Authorization": f"Bearer {token.token}"}

    async def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        """Return the assistant message (``content``, maybe ``tool_calls``) plus ``_usage`` token counts."""
        body: dict[str, Any] = {
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.2,
            "max_tokens": self._s.agent_max_output_tokens,
        }
        if self.is_v1:
            body["model"] = self._s.azure_openai_deployment  # the v1 API selects the deployment by name
        try:
            async with httpx.AsyncClient(
                timeout=self._s.agent_timeout_seconds, transport=self._transport
            ) as client:
                resp = await client.post(
                    self.url,
                    params=None if self.is_v1 else {"api-version": self._s.azure_openai_api_version},
                    headers=await self._headers(),
                    json=body,
                )
        except (httpx.HTTPError, OSError) as exc:
            logger.error("Azure OpenAI request failed: %s", type(exc).__name__)
            raise LlmError("network") from exc
        except Exception as exc:  # credential failures
            logger.error("Azure OpenAI auth failed: %s", type(exc).__name__)
            raise LlmError("auth") from exc
        if resp.status_code != 200:
            logger.error("Azure OpenAI returned %s: %s", resp.status_code, resp.text[:300])
            raise LlmError(f"status {resp.status_code}")
        try:
            data = resp.json()
            message = dict(data["choices"][0]["message"])
            message["_usage"] = data.get("usage") or {}
            return message
        except (KeyError, IndexError, ValueError) as exc:
            logger.error("Azure OpenAI response was malformed")
            raise LlmError("malformed") from exc


_client: AzureOpenAIChat | None = None


def get_llm() -> Llm:
    """FastAPI dependency. Overridden in tests."""
    global _client
    if _client is None:
        _client = AzureOpenAIChat(get_settings())
    return _client
