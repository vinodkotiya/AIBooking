from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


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
