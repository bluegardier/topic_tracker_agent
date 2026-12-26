# Stack e decisões

Uma decisão por linha, com data e motivo. Decisões em aberto ficam no fim até serem tomadas.

## Tomadas

| Data | Decisão | Motivo |
|---|---|---|
| 2026-12-26 | Mesma stack dos irmãos: Python 3.12, uv, Pydantic v2, LangGraph, Postgres, `src/core/` copiado | Reaproveitar o que já foi aprendido e preparar o pacote compartilhado |
| 2026-12-26 | LLM: Gemini (um provedor); routing barato × forte no T8 | Igual aos irmãos; um provedor por vez |
| 2026-12-26 | Tracing: LangSmith | Igual aos irmãos |
| 2026-12-26 | pgvector desde o T1, embeddings do Gemini | Dedup semântico e PT × EN são o centro do projeto; vetor no mesmo banco evita outro serviço |
| 2026-12-26 | Postgres na porta 5434, banco `tracker` | lol usa 5432, market 5433 |
| 2026-12-26 | Entrega: web/API própria (FastAPI) primeiro, e-mail depois | Web permite feedback e ver a timeline; e-mail é só um canal de saída |
| 2026-12-26 | Projeto é a prioridade principal; lol e market em pausa | Decisão do usuário |
| 2026-12-26 | Transform raw → core em Python (não SQL) | URL canônica e extração de texto pedem código; continua idempotente |
| 2026-12-26 | Extração de texto: trafilatura, guardando o HTML em `raw.page` | Reprocessar com outra biblioteca sem baixar de novo |
| 2026-12-26 | Janela de coleta diária (UTC) | Google News só filtra por dia; mesma granularidade nas duas fontes |
| 2026-12-26 | Link do Google News resolvido via `batchexecute` e guardado em `raw.gnews_link` | Sem a URL do veículo não há camada 1 nem texto; endpoint frágil, então o resultado fica em cache |

## Em aberto

| Tema | Opções | Quando decidir |
|---|---|---|
| Modelo de embedding | versão do embedding Gemini e dimensão (768 × 1536 × 3072) | T1, pelo F1 no golden set |
| Front web | Jinja + HTMX × SPA | T3 |
| Fila e agendador | Redis + worker (arq/RQ) × Postgres como fila (`SKIP LOCKED`) × APScheduler | T4 |
| Envio de e-mail | SMTP do Gmail × API do Gmail × serviço transacional | T4 |
| Web search do T6 | Tavily × Brave × Google Programmable Search | T6 |
