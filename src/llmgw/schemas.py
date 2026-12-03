from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    """Formato de entrada, compatível com o essencial da API da OpenAI."""

    model: str = "default"
    messages: list[Message] = Field(min_length=1)
    max_tokens: int = Field(default=1024, ge=1, le=32_000)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class ProviderResult(BaseModel):
    """Resultado normalizado, independente do provedor."""

    provider: str
    model: str
    content: str
    finish_reason: str = "stop"
    usage: Usage = Field(default_factory=Usage)


class Attempt(BaseModel):
    """Registro de cada tentativa (útil para debug e para o cliente)."""

    target: str
    outcome: str  # ok | error | circuit_open
    detail: str | None = None


class GatewayInfo(BaseModel):
    cached: bool = False
    cost_usd: float = 0.0
    attempts: list[Attempt] = Field(default_factory=list)


class Choice(BaseModel):
    index: int = 0
    message: Message
    finish_reason: str = "stop"


class UsageOut(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    model: str
    provider: str
    choices: list[Choice]
    usage: UsageOut
    gateway: GatewayInfo
