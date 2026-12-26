# Visão geral da arquitetura

## Fluxo

```
pedido livre ──> TopicSpec (confirmado) ──> agendador (T4)
                                              │
                         coletores (Google News RSS, GDELT, RSS)
                                              │
                         raw.article (JSON/HTML bruto, fetched_at)
                                              │
                    core.article (URL canônica, texto, idioma, published_at)
                                              │
                  embedding (pgvector) ──> agrupamento em core.story
                                              │
                 agente: relevância ──> novidade (timeline do tópico) ──> resumo com fontes
                                              │
                         delivery (web/API no T3, e-mail no T4) ──> feedback
```

## Componentes

| Componente | Onde | Escrito por |
|---|---|---|
| Coletores, extração de texto, normalização | `src/tracker/sources/`, `collect.py`, `resolve.py`, `pages.py`, `transform.py` | Claude |
| Embeddings e agrupamento | `src/tracker/stories/` | Claude (método), usuário (decisão de limiar via golden set) |
| Grafo do agente (relevância, novidade, resumo) | `src/tracker/graph.py`, `prompts.py` | usuário |
| Tools e consultas do agente | `src/tracker/tools.py` | Claude |
| API e páginas | `src/tracker/api/` | a combinar no T3 |
| Genérico (db, migrate, rate limit) | `src/core/` | copiado (`core_copiado.md`) |

## Banco (Postgres 17 + pgvector, porta 5434)

- `raw`: resposta bruta de cada fonte. Nunca editada; `core` é derivado e reprocessável.
- `core`: `topic` (configuração: única tabela que não sai de `raw`), `article`, `article_sighting`;
  no T1 entram `story`, `story_member`, `article_embedding`.
- `agent`: decisões do agente (novidade, resumo, versão do prompt) e feedback.
- Roles: `ingestor_rw` (coleta), `agent_ro` (leitura do `core`), `agent_rw` (grava só em `agent`).

Detalhe das tabelas: `docs/dados/schema_postgres.md`.
