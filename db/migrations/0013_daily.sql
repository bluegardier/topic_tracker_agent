-- T4 (rodar sozinho todo dia): tarefa diária por tópico, nova tentativa com espera, caixa de falhas e registro das
-- falhas de cada história. Escreve: agent_rw.

-- Tarefa diária (tracker.scheduler) e a caixa de falhas: 'dead' = falhou MAX_ATTEMPTS vezes e saiu da fila.
ALTER TABLE agent.job DROP CONSTRAINT job_kind_check,
    ADD CONSTRAINT job_kind_check CHECK (kind IN ('bootstrap_topic', 'daily_topic'));
ALTER TABLE agent.job DROP CONSTRAINT job_status_check,
    ADD CONSTRAINT job_status_check CHECK (status IN ('queued', 'running', 'done', 'failed', 'dead'));

-- Espera crescente entre tentativas: a tarefa só pode ser tomada depois de not_before.
ALTER TABLE agent.job ADD COLUMN not_before timestamptz;

-- Uma tarefa diária por tópico e data de rodada: rodar o agendador duas vezes no mesmo dia não duplica.
CREATE UNIQUE INDEX job_daily_once ON agent.job (topic_id, (params ->> 'run_date')) WHERE kind = 'daily_topic';

-- Falha técnica de uma história no grafo do dia (dívida do T2): para ver o que falhou e reprocessar só aquilo.
CREATE TABLE agent.run_error (
    run_error_id bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    topic_id     integer     NOT NULL REFERENCES core.topic (topic_id) ON DELETE CASCADE,
    day          date        NOT NULL,
    story_id     bigint,
    node         text,
    kind         text        NOT NULL CHECK (kind IN ('transient', 'malformed', 'permanent', 'unknown')),
    message      text        NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX run_error_topic_day ON agent.run_error (topic_id, day);

COMMENT ON TABLE agent.run_error IS 'Falhas técnicas por história no grafo do dia (T4). Rodar o dia de novo as substitui.';
COMMENT ON TABLE agent.job IS 'Fila de tarefas (T3/T4): bootstrap_topic e daily_topic, retry com espera (not_before) e caixa de falhas (dead).';
