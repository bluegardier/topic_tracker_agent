# `src/core/` copiado do market_events_agent

Copiado em 2026-12-26 de `../market_events_agent/src/core/` (que veio de `../lol_agent/src/core/`).
Vira pacote compartilhado no estágio X do market / T7 daqui; até lá, toda mudança feita num lado é registrada aqui.

| Arquivo | Mudança em relação ao market |
|---|---|
| `db/settings.py` | defaults `postgres_port=5434`, `postgres_db="tracker"`, `db_application_name="topic_tracker_agent"` |
| `db/migrate.py` | nenhuma (exige os roles `ingestor_rw`, `agent_ro`, `agent_rw` criados pela primeira migration) |
| `http/ratelimit.py` | nenhuma |

Ainda não copiado: `tool_errors.py` do lol (depende do LangGraph; entra no T2).
