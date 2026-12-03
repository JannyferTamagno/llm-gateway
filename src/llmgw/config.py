from __future__ import annotations

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class ApiKeyConfig(BaseModel):
    """Configuração de uma chave do gateway (um tenant)."""

    tenant: str
    rpm: int = 60  # requisições por minuto


class Settings(BaseSettings):
    """Configuração via variáveis de ambiente com prefixo LLMGW_."""

    model_config = SettingsConfigDict(env_prefix="LLMGW_", env_file=".env", extra="ignore")

    # Credenciais dos provedores
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_base_url: str = "https://api.anthropic.com"

    # Chaves do gateway: {"sk-gw-xxx": {"tenant": "acme", "rpm": 120}}
    api_keys: dict[str, ApiKeyConfig] = {}

    # Rotas: alias -> lista ordenada de "provedor:modelo" (primeiro = preferido)
    routes: dict[str, list[str]] = {
        "default": ["anthropic:claude-sonnet-5-5", "openai:gpt-4o-mini"],
    }

    # Resiliência
    request_timeout_s: float = 30.0
    max_attempts_per_provider: int = 2
    backoff_base_s: float = 0.3
    breaker_failure_threshold: int = 5
    breaker_cooldown_s: float = 30.0

    # Cache (só para temperature == 0)
    cache_enabled: bool = True
    cache_ttl_s: float = 300.0
    cache_max_entries: int = 1000
