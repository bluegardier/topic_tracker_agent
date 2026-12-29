# Schemas, tabelas e roles

Migrations em `db/migrations/` (SQL puro, aplicadas uma vez pelo `core.db.migrate`). Comentários de cada coluna
estão no próprio banco (`\d+ core.article` no psql).

## Schemas

| Schema | O que guarda | Reprocessável? |
|---|---|---|
| `raw` | respostas brutas: `fetch` (buscas), `gnews_link` (resolução de link), `page` (HTML) | não: é a fonte |
| `core` | `topic` e `topic_query` (configuração) + `article`, `article_sighting`, view `v_article_topic` | sim, a partir de `raw` (menos `topic`) |
| `agent` | saídas do agente e feedback (vazio até o T2) | não: custa LLM |

## Tabelas do T0

- `core.topic`: slug, nome, pedido livre, `exclude_terms[]` (palavras tiradas da busca).
  Desde a 0010, também a ficha do T2 (`TopicSpec`): `entities[]`, `exclusions[]` (o que parece mas não é, em frases,
  para a triagem), `interests[]`, `spec_approved_at` e `spec_origin` (`conversa` ou `arquivo`). Sem ficha aprovada,
  o grafo do dia recusa o tópico. Gravada por `tracker.topic_spec.save_spec` (ingestor_rw).
- `core.topic_query`: as buscas do tópico, uma por (edição, termo). Edição = idioma + região opcional
  (`pt`, `en`, `en-gb`, `ja`, `zh-tw`); o termo muda por idioma (Apex = エーペックスレジェンズ em ja). Migration 0004.
- `raw.fetch`: uma linha por busca (fonte, termo, edição, janela diária UTC), com corpo e erro. Só é apagada
  quando o tópico é apagado (`topic-delete`).
- `raw.gnews_link`: id do Google News → URL do veículo, ou erro com nº de tentativas (desiste em 3).
  Única tabela de `raw` com upsert: é cache de uma consulta externa.
- `raw.page`: HTML da página do artigo; erro `robots`, `network`, `too_large` ou `not_html`.
- `core.article`: um por URL canônica (camada 1) ou, no Google ainda sem link resolvido, por `gn_id`
  (`canonical_url` NULL). Ao resolver, ganha a URL ou é fundido no artigo que já a tem. Datas: `published_at`
  (pubDate do Google, senão seendate do GDELT), `page_published_at` (metadado da página), `first_seen_at`
  (nossa primeira coleta). `text` + `text_status` (só artigos com URL têm página baixada).
- `core.topic_source` (0008): fonte oficial do tópico, ex.: `(apex, steam, 1172470)`. Artigo vindo dela tem
  `official = true` e texto da própria fonte (`text_status = feed`, sem baixar página).
- `agent.delivery` (0009): notícia entregue (`StoryUpdate`), uma por (tópico, história, dia); rodar o dia de novo
  substitui. `agent.delivered_fact`: os fatos de cada entrega, com o trecho e o artigo. A linha do tempo do tópico
  (`tracker.story_input.topic_timeline`) sai daqui. `agent_rw` grava e lê; apaga só fatos (para regravar um dia).
  Desde a 0012: `verified` (false = entrega sem verificação, caminho seguro da novidade) e `source_article_ids`.
- `agent.job` (0011): fila de tarefas em segundo plano da API (`tracker.jobs`; `queued → running → done/failed`).
- `agent.feedback` (0011): útil, repetida, irrelevante ou categoria errada sobre uma entrega (`tracker.feedback`).
- `agent.day_run` (0011): uma linha por tópico e dia rodado: histórias, entregues, ocultas por motivo (`jsonb`), erros
  e avisos. Gravada pelo `save_day`; é a linha "N ocultas" da página.
- Schema `agent_graph` (0011): checkpoints do LangGraph (conversas pausadas). Tabelas criadas pelo `setup()` do
  `PostgresSaver`, rodado pela API como `agent_rw`, que tem `CREATE` só neste schema.
- `core.article_sighting`: cada item de cada busca, com o que a fonte informou. É a base para medir
  sobreposição entre buscas e fontes e o efeito do dedup.

## Roles

| Role | Pode |
|---|---|
| `ingestor_rw` | ler e escrever em `raw` e `core` (coleta e transform) |
| `agent_ro` | só `SELECT` em `core`; sessão read-only, timeout 10 s; não vê `raw` (testado) |
| `agent_rw` | `SELECT` em `core`; `SELECT/INSERT/UPDATE` em `agent`, `DELETE` só em `agent.delivered_fact`; timeout 30 s |

## Transformação

Em Python (`tracker.transform`), não em SQL como no market: a URL canônica e a extração de texto (trafilatura)
precisam de código. Idempotente; `--full` reprocessa tudo a partir de `raw`.
