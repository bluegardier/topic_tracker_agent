# Schemas, tabelas e roles

Migrations em `db/migrations/` (SQL puro, aplicadas uma vez pelo `core.db.migrate`). Comentários de cada coluna
estão no próprio banco (`\d+ core.article` no psql).

## Schemas

| Schema | O que guarda | Reprocessável? |
|---|---|---|
| `raw` | respostas brutas: `fetch` (buscas), `gnews_link` (resolução de link), `page` (HTML) | não: é a fonte |
| `core` | `topic` (configuração) + `article`, `article_sighting`, view `v_article_topic` | sim, a partir de `raw` (menos `topic`) |
| `agent` | saídas do agente e feedback (vazio até o T2) | não: custa LLM |

## Tabelas do T0

- `core.topic`: slug, nome, pedido livre, `search_terms[]`, `exclude_terms[]`, `languages[]` (pt/en).
- `raw.fetch`: uma linha por busca (fonte, termo, idioma, janela diária UTC), com corpo e erro. Nunca editada.
- `raw.gnews_link`: id do Google News → URL do veículo, ou erro com nº de tentativas (desiste em 3).
  Única tabela de `raw` com upsert: é cache de uma consulta externa.
- `raw.page`: HTML da página do artigo; erro `robots`, `network`, `too_large` ou `not_html`.
- `core.article`: um por URL canônica (camada 1). Datas: `published_at` (pubDate do Google, senão seendate do GDELT),
  `page_published_at` (metadado da página), `first_seen_at` (nossa primeira coleta). `text` + `text_status`.
- `core.article_sighting`: cada item de cada busca, com o que a fonte informou. `article_id` NULL enquanto o link
  do Google News não foi resolvido. É a base para medir sobreposição entre fontes e o efeito do dedup.

## Roles

| Role | Pode |
|---|---|
| `ingestor_rw` | ler e escrever em `raw` e `core` (coleta e transform) |
| `agent_ro` | só `SELECT` em `core`; sessão read-only, timeout 10 s; não vê `raw` (testado) |
| `agent_rw` | `SELECT` em `core`; `SELECT/INSERT/UPDATE` em `agent`; timeout 30 s |

## Transformação

Em Python (`tracker.transform`), não em SQL como no market: a URL canônica e a extração de texto (trafilatura)
precisam de código. Idempotente; `--full` reprocessa tudo a partir de `raw`.
