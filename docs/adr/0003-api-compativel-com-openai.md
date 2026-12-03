# ADR-0003: Contrato de API parecido com o da OpenAI, com extensão `gateway`

**Status:** aceita

## Decisão

`POST /v1/chat/completions` com `model`, `messages`, `max_tokens`, `temperature` e resposta no formato `choices[].message` / `usage`. O campo `model` aceita:

- um **alias de rota** (`default`), resolvido para uma lista ordenada de `provedor:modelo`;
- um **destino direto** (`anthropic:claude-sonnet-5-5`), sem fallback.

A resposta ganha um bloco `gateway` (`cached`, `cost_usd`, `attempts`) e o campo `provider`.

## Consequências

- Clientes e SDKs que falam o formato OpenAI migram trocando apenas a `base_url`.
- Os provedores ficam atrás de uma interface (`Provider`); adicionar um novo provedor é implementar `complete()` e classificar os erros.
- Streaming (SSE) e tool calling ficam fora do MVP e estão no roadmap.
