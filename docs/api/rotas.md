# API do T3 (`tracker.api`)

FastAPI em `src/tracker/api/`. Sobe com `uv run python -m tracker.api` (só em `127.0.0.1:8000`). Documentação
interativa em `/api/v1/docs` (OpenAPI em `/api/v1/openapi.json`).

## Acesso

- Cabeçalho `X-API-Key` = `TRACKER_API_KEY` do `.env`, comparado com `hmac.compare_digest` (tempo constante).
- Sem `TRACKER_API_KEY` configurada, a API **não sobe** (falha fechada). Sem chave ou com chave errada: `401`.
- `/api/v1/health` é a única rota aberta.

## Rotas (`/api/v1`)

| Rota | O que faz |
|---|---|
| `GET /topics` | Tópicos com ficha, `active`, nº de entregas e última entrega |
| `POST /conversations` `{request}` | Abre a conversa de criação; devolve a primeira pausa (`question` ou `confirm` com `spec`) |
| `POST /conversations/{id}/reply` `{text}` | Retoma a conversa (`Command(resume=text)`); com `s` grava a ficha e responde **`202`** + `Location: /api/v1/jobs/{id}` |
| `GET /conversations/{id}` | Estado atual, lido do checkpointer (não enfileira nada) |
| `GET /jobs`, `GET /jobs/{id}` | Tarefas em segundo plano: status, etapa, progresso, erro |
| `GET /topics/{slug}/timeline?since&until` | Entregas do tópico com fatos, fontes e o feedback já dado |
| `GET /digest?day=` | Resumo do dia (padrão: hoje): entregas de cada tópico ativo + ocultas por motivo (`agent.day_run`) |
| `POST /feedback` | `util`, `repetida`, `irrelevante` ou `categoria_errada` (esta exige `category_suggested`); `201` |
| `PATCH /topics/{slug}` `{active}` | Parar ou voltar a rastrear; a linha do tempo fica |
| `DELETE /topics/{slug}?confirm={slug}` | Apaga de vez; sem `confirm` igual ao slug: `400` |

## Conversa pela web

O grafo de `tracker.conversation` para no `interrupt` entre uma requisição e outra. O estado fica no checkpointer
Postgres (`PostgresSaver`, schema `agent_graph`, papel `agent_rw`), com `thread_id` = `conversation_id`. Reiniciar a
API não perde a conversa (testado). Os tipos próprios do estado (`TopicSpec`, `SearchQuery`) estão liberados no
serializador (`api/checkpointer.py`).

Exemplo: `POST /conversations {"request": "quero acompanhar o Silksong"}` devolve uma `question` (faltam exclusões e
interesses). A resposta volta como `confirm` com a ficha. Com `{"text": "s"}`, vem `202`, `status = saved` e `job_id`.
Responder de novo a uma conversa já terminada dá `409`; uma conversa que não existe dá `404`.

## Erros

- `422`: entrada inválida (Pydantic), ex.: `kind` desconhecido, ou `categoria_errada` sem categoria.
- `404`: tópico, entrega, tarefa ou conversa inexistente (`LookupError` vira `404`).
- `500`: erro não previsto; o log tem o `request_id`.

## Papéis no banco

Uma conexão por requisição, com commit no fim (ou rollback se der erro):
- `agent_rw` para leitura e para gravar em `agent.*`;
- `ingestor_rw` para `PATCH` e `DELETE` (dono de `core.topic`).

`ingestor_rw` não lê `agent.*`, por isso o `PATCH` usa as duas conexões.

Os testes (`tests/test_api.py`) trocam as duas por uma conexão admin com rollback, então **não pegam erro de
privilégio**. Foi assim que o `PATCH` passou nos testes e falhou no ponta a ponta. Privilégio novo se confere com o
papel real.

## Trace

- Cada requisição ganha um `X-Request-ID`, que vai para o log (método, rota, status, ms) e para o `metadata` da
  conversa.
- A tarefa leva `job_id` e `topic` no `metadata`.
- Enquanto a cota do LangSmith estiver esgotada, o log com `request_id` é o trace (dívida do T3).
