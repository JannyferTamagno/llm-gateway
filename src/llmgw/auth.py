from __future__ import annotations

import hmac

from fastapi import HTTPException, Request, status

from llmgw.config import ApiKeyConfig, Settings


def authenticate(request: Request) -> ApiKeyConfig:
    """Dependência FastAPI: valida 'Authorization: Bearer <chave>' e devolve a config do tenant."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")

    settings: Settings = request.app.state.settings
    found: ApiKeyConfig | None = None
    for key, cfg in settings.api_keys.items():
        # compare_digest em todas as chaves: evita vazar informação por tempo de resposta
        if hmac.compare_digest(key.encode(), token.encode()):
            found = cfg
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid api key")
    return found
