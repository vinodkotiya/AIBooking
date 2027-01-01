import logging
from functools import lru_cache
from urllib.parse import urlparse

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

DEFAULT_PUBLIC_BASE_URL = "https://booking.onekarma.ai"
_warned_base_url = False


class Settings(BaseSettings):
    """Settings read from environment variables only (no .env file)."""

    model_config = SettingsConfigDict(extra="ignore")

    # Azure Cosmos DB for NoSQL. Empty key means DefaultAzureCredential (managed identity).
    cosmos_endpoint: str = ""
    cosmos_key: str = ""
    cosmos_database: str = "booking"

    # Comma-separated CORS origins. Kept as str: pydantic-settings would parse a
    # list-typed env var as JSON. FRONTEND_ORIGIN is the legacy single-origin fallback.
    frontend_origins: str = ""
    frontend_origin: str = "http://localhost:5173"

    # Microsoft Entra ID (single app registration)
    entra_tenant_id: str = ""
    entra_client_id: str = ""

    # Token validation overrides (comma-separated where plural). Empty means derive
    # from ENTRA_TENANT_ID / ENTRA_CLIENT_ID (workforce defaults).
    auth_issuers: str = ""
    auth_jwks_url: str = ""
    auth_audiences: str = ""

    # Onboarding rate limit (per oid)
    onboarding_rate_limit: int = 5
    onboarding_rate_window_seconds: int = 60

    # Azure Communication Services Email. Empty means email is off.
    acs_email_connection_string: str = ""
    acs_email_endpoint: str = ""
    email_sender: str = ""

    # Public site address used in manage links and emails.
    public_base_url: str = DEFAULT_PUBLIC_BASE_URL

    # Public address of this API, used as `servers` in the /api/v1 OpenAPI file.
    # Empty means derive it from the incoming request.
    api_public_url: str = ""

    # Azure OpenAI for the chat booking agent (/api/v1/agent). The agent is off until the
    # endpoint and deployment are set. Empty key means managed identity (DefaultAzureCredential,
    # role "Cognitive Services OpenAI User").
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_deployment: str = ""
    azure_openai_api_version: str = "2024-10-21"
    agent_max_tool_rounds: int = 5
    agent_timeout_seconds: float = 45.0
    # Cost and abuse limits for the chat agent. 0 disables a token budget.
    agent_max_output_tokens: int = 350
    agent_conversation_max_turns: int = 30  # customer messages per conversation
    agent_conversation_token_budget: int = 120000  # total model tokens per conversation
    agent_tenant_daily_token_budget: int = 1000000  # total model tokens per business per UTC day
    agent_hourly_messages_per_caller: int = 60  # per API key or IP

    @property
    def public_base_url_clean(self) -> str:
        value = (self.public_base_url or "").strip().rstrip("/")
        parsed = urlparse(value)
        ok = bool(parsed.netloc) and (
            parsed.scheme == "https"
            or (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"))
        )
        if not ok:
            global _warned_base_url
            if not _warned_base_url:
                _warned_base_url = True
                logger.warning("PUBLIC_BASE_URL is invalid; using the default value")
            return DEFAULT_PUBLIC_BASE_URL
        return value

    @staticmethod
    def _split(value: str) -> list[str]:
        return [i for i in (p.strip() for p in value.split(",")) if i]

    @property
    def issuer_list(self) -> list[str]:
        return self._split(self.auth_issuers)

    @property
    def audience_list(self) -> list[str]:
        return self._split(self.auth_audiences)

    @property
    def frontend_origin_list(self) -> list[str]:
        items = [o.strip() for o in self.frontend_origins.split(",")]
        items = [o for o in items if o]
        if items:
            return items
        fallback = self.frontend_origin.strip()
        return [fallback] if fallback else []


@lru_cache
def get_settings() -> Settings:
    return Settings()
