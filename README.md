# LLM Gateway

Gateway assíncrono em **FastAPI** que fica na frente de provedores de LLM (Anthropic e OpenAI) e oferece uma API única, resiliente e observável.

Em vez de cada aplicação falar direto com um provedor, todas falam com o gateway. Ele cuida de autenticação, limites de uso, cache, troca automática de provedor em caso de falha e medição de custo.

## O que ele faz

- **API única** num formato parecido com o da OpenAI, independente de qual provedor responde
- **Roteamento por alias** (`default`) ou destino direto (`anthropic:claude-haiku-5-5`)
- **Retry com backoff e jitter**, **fallback** entre provedores e **circuit breaker** por provedor
- **Cache** de respostas determinísticas (`temperature: 0`), isolado por tenant
- **Rate limit** por chave (janela deslizante de 60 s)
- **Custo estimado** por requisição e por tenant
- **Métricas Prometheus**, `x-request-id` e log por requisição
- **Compatibilidade entre modelos:** se um modelo recusar `temperature`, o gateway repete a chamada sem o parâmetro

## Como funciona

```mermaid
flowchart LR
    C[Cliente] -->|Bearer sk-gw-...| A[FastAPI]
    A --> AU[Auth + Rate limit]
    AU --> CA{Cache hit?}
    CA -- sim --> R[Resposta]
    CA -- não --> RT[Router]
    RT -->|1º destino| P1[Anthropic]
    RT -.->|fallback| P2[OpenAI]
    RT --> CB[Circuit breaker por provedor]
    RT --> CO[Custo + Métricas]
    CO --> R
    A --> M["/metrics"]
```

1. Valida a chave do gateway e identifica o tenant.
2. Confere o limite de requisições por minuto.
3. Se a requisição é cacheável e já foi respondida, devolve a resposta guardada.
4. Senão, envia ao primeiro destino da rota. Em caso de erro temporário, tenta de novo; esgotadas as tentativas, passa ao próximo destino.
5. Calcula o custo, registra métricas e devolve a resposta no formato único.

As decisões de arquitetura estão em [`docs/adr`](docs/adr).

## Pré-requisitos

- **Python 3.11 ou superior**
- Pelo menos **uma chave de API** de provedor (veja [Como obter as chaves](#como-obter-as-chaves))
- Opcional: Docker, para subir tudo com Prometheus e Grafana

> **Windows:** use o **WSL** (Ubuntu) e siga os comandos de Linux abaixo. Os comandos de `cp`, `source` e `export` não funcionam no PowerShell.

## Instalação

```bash
git clone https://github.com/JannyferTamagno/llm-gateway.git
cd llm-gateway

python3 -m venv .venv
source .venv/bin/activate        # o prompt passa a mostrar (.venv)
pip install -e ".[dev]"

cp .env.example .env
```

Se o `python3 -m venv` reclamar de `ensurepip` no Ubuntu/WSL, instale o pacote e repita:

```bash
sudo apt update && sudo apt install -y python3-venv
```

> O venv é obrigatório em sistemas Debian/Ubuntu recentes: sem ele o `pip` recusa instalar com o erro `externally-managed-environment`.

## Como obter as chaves

As chaves de API vêm dos consoles de desenvolvedor, e **são separadas das assinaturas de chat** (Claude Pro, ChatGPT Plus). O uso da API é pré-pago e exige crédito.

**Anthropic**

1. Acesse [console.anthropic.com](https://console.anthropic.com) e entre.
2. Em **Billing**, adicione crédito.
3. Em **API Keys**, crie uma chave. Ela começa com `sk-ant-` e **aparece uma única vez**.

**OpenAI**

1. Acesse [platform.openai.com](https://platform.openai.com) e entre.
2. Em **Billing**, adicione crédito.
3. Em **API keys**, crie uma chave. Ela começa com `sk-` e também aparece uma única vez.

Uma chave basta para começar. Para ver o fallback entre provedores funcionando, configure as duas.

> **Segurança:** nunca coloque chaves no código nem as compartilhe em chats ou issues. O `.env` já está no `.gitignore`. Se uma chave vazar, revogue-a no console e crie outra.

## Configuração

Edite o `.env`. Os valores vão **sem aspas e sem espaços** em volta do `=`:

```dotenv
LLMGW_ANTHROPIC_API_KEY=sk-ant-...
LLMGW_OPENAI_API_KEY=
LLMGW_API_KEYS={"sk-gw-troque-esta-chave":{"tenant":"dev","rpm":60}}
LLMGW_ROUTES={"default":["anthropic:claude-haiku-5-5","openai:gpt-4o-mini"]}
```

| Variável | Descrição | Padrão |
| ---------- | ----------- | -------- |
| `LLMGW_ANTHROPIC_API_KEY` | Chave da Anthropic. Vazia = provedor desativado | – |
| `LLMGW_OPENAI_API_KEY` | Chave da OpenAI. Vazia = provedor desativado | – |
| `LLMGW_API_KEYS` | JSON: chave do gateway → `tenant` e `rpm` (requisições por minuto) | `{}` |
| `LLMGW_ROUTES` | JSON: alias → lista ordenada de `provedor:modelo` | `default` com Sonnet e `gpt-4o-mini` |
| `LLMGW_REQUEST_TIMEOUT_S` | Timeout por chamada ao provedor | `30` |
| `LLMGW_MAX_ATTEMPTS_PER_PROVIDER` | Tentativas por provedor antes do fallback | `2` |
| `LLMGW_BREAKER_FAILURE_THRESHOLD` | Falhas consecutivas que abrem o circuito | `5` |
| `LLMGW_BREAKER_COOLDOWN_S` | Tempo com o circuito aberto | `30` |
| `LLMGW_CACHE_ENABLED` | Liga/desliga o cache | `true` |
| `LLMGW_CACHE_TTL_S` | Validade do cache | `300` |

Pontos de atenção:

- **Os nomes de modelo precisam existir na sua conta.** Se algum não existir, o provedor devolve erro 404/400 e a mensagem aparece na resposta do gateway. Ajuste em `LLMGW_ROUTES`.
- A chave do gateway (`sk-gw-...`) é a que **os clientes** usam. Troque o valor de exemplo por algo aleatório se o serviço for acessível fora da sua máquina.
- Com um provedor só, o destino sem chave é pulado e aparece como `not configured` no histórico de tentativas.
- O `.env` só é lido na inicialização. **Reinicie o servidor** depois de editá-lo (o `--reload` observa apenas arquivos `.py`).

## Rodando

**Direto, com Python** (venv ativo):

```bash
uvicorn llmgw.main:app_factory --factory --reload
```

O servidor sobe em `http://localhost:8000`. A documentação interativa fica em `http://localhost:8000/docs`.

**Com Docker** (gateway + Prometheus + Grafana):

```bash
docker compose up --build
```

| Serviço | Endereço |
|---------|----------|
| Gateway | <http://localhost:8000> |
| Prometheus | <http://localhost:9090> |
| Grafana | <http://localhost:3000> |

No WSL, o Docker Desktop precisa estar com a integração WSL ligada: **Settings > Resources > WSL Integration**.

## Uso

```bash
curl -s localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer sk-gw-troque-esta-chave" \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Diga olá em uma frase."}],"temperature":0}' \
  | python3 -m json.tool
```

Resposta:

```json
{
  "id": "gw-...",
  "object": "chat.completion",
  "model": "claude-haiku-5-5",
  "provider": "anthropic",
  "choices": [
    {
      "index": 0,
      "message": {"role": "assistant", "content": "Olá, tudo bem com você?"},
      "finish_reason": "stop"
    }
  ],
  "usage": {"prompt_tokens": 19, "completion_tokens": 14, "total_tokens": 33},
  "gateway": {
    "cached": false,
    "cost_usd": 0.000089,
    "attempts": [{"target": "anthropic:claude-haiku-5-5", "outcome": "ok", "detail": null}]
  }
}
```

Campos do pedido:

| Campo | Descrição |
| ------- | ----------- |
| `messages` | Lista de `{role, content}` com `role` em `system`, `user` ou `assistant` (obrigatório) |
| `model` | Alias de rota (padrão `default`) ou destino direto `provedor:modelo` |
| `max_tokens` | Limite de tokens da resposta (padrão 1024) |
| `temperature` | De 0 a 2. Com `0`, a resposta pode ser cacheada |

Para chamar um modelo específico, sem fallback, use o destino direto:

```json
{"model": "anthropic:claude-haiku-5-5", "messages": [...]}
```

## Testando cada funcionalidade

**Cache.** Rode o mesmo `curl` com `temperature: 0` duas vezes. Na segunda, `gateway.cached` vem `true` e não há nova chamada ao provedor. Sem `temperature: 0`, nunca há cache.

> Alguns modelos não aceitam `temperature`. O gateway remove o parâmetro ao falar com o provedor, mas o cache continua valendo para pedidos com `temperature: 0`: a primeira resposta é guardada e repetida até expirar.

**Rate limit.** Ponha `"rpm":2` em `LLMGW_API_KEYS`, reinicie e faça 3 chamadas seguidas. A terceira devolve `429` com o header `Retry-After`.

**Autenticação.** Mande um `Bearer` inválido e confira o `401`.

**Fallback entre provedores** (precisa das duas chaves, com crédito):

1. Estrague de propósito a chave da Anthropic no `.env` (apague alguns caracteres) e reinicie.
2. Rode o `curl` normal, com `model` igual a `default` ou sem o campo.
3. Em `gateway.attempts`, veja a Anthropic com `error` (HTTP 401) e a OpenAI com `ok`. O campo `provider` da resposta vem `openai`.
4. Restaure a chave correta.

**Métricas.**

```bash
curl -s localhost:8000/metrics | grep llmgw
```

## Endpoints

| Rota | Descrição |
| ------ | ----------- |
| `POST /v1/chat/completions` | Completion unificada (exige `Authorization: Bearer`) |
| `GET /healthz` | Verificação de vida do serviço |
| `GET /metrics` | Métricas Prometheus |
| `GET /docs` | Documentação interativa (Swagger) |

### Códigos de erro

| Código | Significado |
| -------- | ------------- |
| `400` | Modelo ou rota desconhecidos, ou pedido inválido recusado pelo provedor |
| `401` | Chave do gateway ausente ou inválida |
| `429` | Rate limit do gateway (traz `Retry-After`) |
| `502` | Todos os destinos falharam. O corpo traz o histórico de tentativas e a mensagem de cada provedor |

## Problemas comuns

| Sintoma | Causa provável e solução |
| --------- | -------------------------- |
| `externally-managed-environment` no `pip install` | Falta o venv. Rode `python3 -m venv .venv` e `source .venv/bin/activate` |
| `401 invalid api key` | O token do `Authorization: Bearer` não bate com nenhuma chave de `LLMGW_API_KEYS` |
| `502` com `not configured` | Nenhum provedor da rota tem chave. Preencha ao menos uma no `.env` e reinicie |
| `502` com `HTTP 404`/`400` do provedor | O nome do modelo não existe na sua conta. Corrija `LLMGW_ROUTES` |
| `502` com `HTTP 429` e "no credits remaining" | Sem saldo no provedor. Adicione crédito no console dele |
| `HTTP 400` citando `temperature` | O gateway remove o parâmetro e repete sozinho. Se persistir, atualize o projeto |
| Mudei o `.env` e nada mudou | Reinicie o servidor. O `.env` é lido só na inicialização |
| `docker compose` reclama que `.env` não existe | Rode `cp .env.example .env` antes |

## Métricas principais

`llmgw_requests_total{provider,model,status}` · `llmgw_provider_latency_seconds` · `llmgw_tokens_total{provider,direction}` · `llmgw_cost_usd_total{tenant}` · `llmgw_cache_total{result}` · `llmgw_fallbacks_total` · `llmgw_rate_limited_total{tenant}`

## Desenvolvimento

```bash
pytest -q                          # testes, com provedores simulados e sem rede
ruff check . && ruff format --check .
mypy src                           # tipagem estrita
```

Os testes cobrem a classificação de erros por provedor, retry, fallback e circuit breaker (com relógio e `sleep` injetáveis), cache, rate limit, custo, a API ponta a ponta e o tratamento de parâmetros recusados pelo modelo. Não precisam de chaves nem de internet.

## Estrutura

```
src/llmgw/
  main.py        # app FastAPI, rotas e middleware
  router.py      # resolução de rotas, retry, fallback e circuit breaker
  providers/     # integrações: Anthropic e OpenAI (+ classificação de erros)
  cache.py       # cache LRU com TTL
  ratelimit.py   # janela deslizante por chave
  costs.py       # tabela de preços e cálculo de custo
  metrics.py     # métricas Prometheus
  auth.py        # autenticação por Bearer
  config.py      # configuração via variáveis de ambiente
tests/           # testes unitários e de API
docs/adr/        # decisões de arquitetura
deploy/          # configuração do Prometheus
```

## Limitações conhecidas

- **Cache e rate limit são em memória, por processo.** Com várias réplicas, cada uma tem o seu (veja o [ADR-0002](docs/adr/0002-estado-em-memoria-vs-redis.md)).
- **A tabela de preços** em `src/llmgw/costs.py` é de referência. Confira os valores oficiais antes de usar o custo para qualquer cobrança.
- **Erros 429 por falta de crédito** são tratados como temporários e repetidos. O ideal é passar direto ao próximo provedor.
- Sem streaming (SSE) nem tool calling por enquanto.


## Licença

MIT
