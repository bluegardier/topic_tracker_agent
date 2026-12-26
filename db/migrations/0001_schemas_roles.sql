-- Schemas, extensão vetorial e roles de menor privilégio.
-- As senhas dos roles são aplicadas pelo runner (src/core/db/migrate.py) a partir do .env.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS agent;

COMMENT ON SCHEMA raw   IS 'Respostas brutas das fontes (RSS, JSON, HTML), sem transformação. Fonte para reprocessar core sem refazer requisições.';
COMMENT ON SCHEMA core  IS 'Tópicos (configuração) e tabelas normalizadas derivadas de raw. É o schema lido pelo agente.';
COMMENT ON SCHEMA agent IS 'Saídas do agente (novidade, resumos) e feedback. Não é reprocessável: custa chamada de LLM.';

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ingestor_rw') THEN
        CREATE ROLE ingestor_rw LOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_ro') THEN
        CREATE ROLE agent_ro LOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_rw') THEN
        CREATE ROLE agent_rw LOGIN;
    END IF;
END $$;

-- Ninguém além do dono cria objetos em public.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- ingestor_rw: lê e escreve em raw e core.
GRANT USAGE ON SCHEMA raw, core TO ingestor_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA raw, core
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ingestor_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA raw, core
    GRANT USAGE, SELECT ON SEQUENCES TO ingestor_rw;

-- Funções só para quem foi autorizado (o padrão do Postgres é EXECUTE para PUBLIC).
ALTER DEFAULT PRIVILEGES IN SCHEMA core REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA core GRANT EXECUTE ON FUNCTIONS TO ingestor_rw;

-- agent_ro: só leitura em core, sessão read-only e com timeout curto. Não enxerga raw nem agent.
GRANT USAGE ON SCHEMA core TO agent_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA core GRANT SELECT ON TABLES TO agent_ro;
ALTER ROLE agent_ro SET statement_timeout = '10s';
ALTER ROLE agent_ro SET default_transaction_read_only = on;

-- agent_rw: lê core e grava só no schema agent (decisões e feedback). Não toca em raw.
GRANT USAGE ON SCHEMA core, agent TO agent_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA core GRANT SELECT ON TABLES TO agent_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent
    GRANT SELECT, INSERT, UPDATE ON TABLES TO agent_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent
    GRANT USAGE, SELECT ON SEQUENCES TO agent_rw;
ALTER ROLE agent_rw SET statement_timeout = '30s';
