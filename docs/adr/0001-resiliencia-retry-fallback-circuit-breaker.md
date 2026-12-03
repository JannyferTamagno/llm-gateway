# ADR-0001: Retry, fallback e circuit breaker no roteador

**Status:** aceita

## Contexto

Provedores de LLM têm falhas parciais frequentes (429, 5xx, timeouts) e latência variável. Um gateway que repassa o erro ao cliente não agrega disponibilidade.

## Decisão

Classificar cada erro do provedor em dois eixos (`ProviderError`):

| Erro | retryable | fallback |
|------|-----------|----------|
| 429, 5xx, timeout, erro de rede | sim | sim |
| 401/403 (chave inválida no provedor) | não | sim |
| Demais 4xx (ex.: 400) | não | não |

- **Retry** no mesmo provedor com backoff exponencial + jitter, até `max_attempts_per_provider`.
- **Fallback** para o próximo destino da rota quando o provedor esgota as tentativas.
- **Erros do cliente (400)** não são repetidos nem trocados de provedor: falhariam em qualquer lugar e só gastariam tempo/custo.
- **Circuit breaker** por provedor (N falhas consecutivas abre por um cooldown; depois, half-open com uma tentativa). Evita pagar o timeout completo a cada requisição quando um provedor está fora.

## Consequências

- Maior disponibilidade percebida; a resposta informa o histórico de tentativas (`gateway.attempts`).
- Latência no pior caso = soma dos timeouts. Mitigação futura: deadline global por requisição e *hedged requests*.
- O estado do breaker é por processo. Com várias réplicas, cada uma aprende separadamente (aceitável no MVP).
