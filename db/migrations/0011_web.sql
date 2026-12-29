-- T3 (página web e API): fila de tarefas, feedback do usuário, resumo de cada rodada do dia e o estado das conversas.
-- Escreve: agent_rw (as três tabelas de agent e o schema agent_graph). Lê: agent_rw.

-- Fila de tarefas em segundo plano (ex.: coletar um tópico recém-criado). O worker da API toma a próxima com
-- FOR UPDATE SKIP LOCKED; uma tarefa "running" órfã (a API caiu no meio) volta para "queued" quando a API sobe.
CREATE TABLE agent.job (
    job_id      bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind        text        NOT NULL CHECK (kind IN ('bootstrap_topic')),
    topic_id    integer     REFERENCES core.topic (topic_id) ON DELETE CASCADE,
    params      jsonb       NOT NULL DEFAULT '{}',
    status      text        NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    step        text,
    progress    jsonb       NOT NULL DEFAULT '{}',
    error       text,
    attempts    integer     NOT NULL DEFAULT 0,
    created_at  timestamptz NOT NULL DEFAULT now(),
    started_at  timestamptz,
    finished_at timestamptz
);
CREATE INDEX job_status_created ON agent.job (status, created_at);

-- Feedback sobre uma notícia entregue. Vira caso candidato do gabarito (tracker.golden.feedback_export).
CREATE TABLE agent.feedback (
    feedback_id        bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    delivery_id        bigint      NOT NULL REFERENCES agent.delivery (delivery_id) ON DELETE CASCADE,
    kind               text        NOT NULL CHECK (kind IN ('util', 'repetida', 'irrelevante', 'categoria_errada')),
    category_suggested text        CHECK (category_suggested IN ('oficial', 'rumor', 'bastidores', 'patch_notes',
                                                                 'andamento', 'polemica', 'misc')),
    note               text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    CHECK ((kind = 'categoria_errada') = (category_suggested IS NOT NULL))
);
CREATE INDEX feedback_delivery ON agent.feedback (delivery_id);

-- Resumo de cada rodada do grafo do dia (gravado pelo save_day). As ocultas só existiam na memória do DayState.
CREATE TABLE agent.day_run (
    topic_id    integer     NOT NULL REFERENCES core.topic (topic_id) ON DELETE CASCADE,
    day         date        NOT NULL,
    stories     integer     NOT NULL,
    delivered   integer     NOT NULL,
    hidden      jsonb       NOT NULL DEFAULT '{}',   -- contagem por motivo: {"repeat": 2, "fora_do_topico": 1}
    errors      text[]      NOT NULL DEFAULT '{}',
    warnings    text[]      NOT NULL DEFAULT '{}',
    finished_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (topic_id, day)
);

COMMENT ON TABLE agent.job      IS 'Fila de tarefas em segundo plano da API (T3). A fila de verdade (Redis/RabbitMQ) fica para o T4.';
COMMENT ON TABLE agent.feedback IS 'Feedback do usuário sobre uma entrega: útil, repetida, irrelevante ou categoria errada.';
COMMENT ON TABLE agent.day_run  IS 'Uma linha por tópico e dia rodado: histórias, entregues, ocultas por motivo, erros e avisos.';

-- Estado das conversas de criação de tópico (checkpointer do LangGraph). As tabelas são criadas pelo setup() do
-- PostgresSaver, rodado pela API como agent_rw (tracker.api.checkpointer): por isso o agent_rw tem CREATE aqui.
CREATE SCHEMA IF NOT EXISTS agent_graph;
COMMENT ON SCHEMA agent_graph IS 'Checkpoints do LangGraph (conversas pausadas no interrupt). Dono das tabelas: agent_rw.';
GRANT USAGE, CREATE ON SCHEMA agent_graph TO agent_rw;
