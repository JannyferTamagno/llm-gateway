# ADR-0002: Estado (cache e rate limit) em memória no MVP

**Status:** aceita para o MVP; revisitar ao escalar horizontalmente

## Contexto

Cache de respostas e rate limit precisam de estado. Redis é a escolha usual em produção, mas adiciona infraestrutura, latência de rede e superfície de falha.

## Decisão

Começar com implementações em memória (`TTLCache` LRU, `SlidingWindowRateLimiter`) atrás de interfaces pequenas e testáveis (relógio injetável).

## Consequências

- **Prós:** zero dependências, testes determinísticos, latência mínima.
- **Contras:** com N réplicas, o limite efetivo vira N × rpm e o cache não é compartilhado.
- **Evolução:** trocar por backends Redis (janela deslizante com sorted set ou script Lua; cache com `SET EX`) sem mudar as rotas.

## Regras de cache

- Só cacheia requisições com `temperature == 0` (respostas deterministicas).
- A chave inclui o **tenant**: tenants nunca compartilham cache (evita vazamento entre clientes).
