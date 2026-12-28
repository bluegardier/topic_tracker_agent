-- O que foi entregue ao usuário (T2, passo 8). É a memória do sistema: a linha do tempo de um tópico, usada pela
-- novidade do dia seguinte, sai daqui. Não é reprocessável (custa chamada de LLM), por isso fica em `agent`.
-- Escreve: agent_rw. Lê: agent_rw (o agent_ro não enxerga o schema agent).

CREATE TABLE agent.delivery (
    delivery_id    bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    topic_id       integer     NOT NULL REFERENCES core.topic (topic_id) ON DELETE CASCADE,
    -- A história pode sumir num `stories --rebuild`; a entrega continua valendo (o fato foi entregue).
    story_id       bigint      REFERENCES core.story (story_id) ON DELETE SET NULL,
    day            date        NOT NULL,
    headline       text        NOT NULL,
    summary        text        NOT NULL,
    category       text        NOT NULL CHECK (category IN ('oficial', 'rumor', 'bastidores', 'patch_notes',
                                                            'andamento', 'polemica', 'misc')),
    novelty        text        NOT NULL CHECK (novelty IN ('new', 'update')),
    importance     text        NOT NULL CHECK (importance IN ('alta', 'media', 'baixa')),
    confidence     real        NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    prompt_version text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    -- Rodar o mesmo dia de novo substitui a entrega em vez de duplicar (idempotência).
    UNIQUE (topic_id, story_id, day)
);

CREATE TABLE agent.delivered_fact (
    fact_id     bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    delivery_id bigint  NOT NULL REFERENCES agent.delivery (delivery_id) ON DELETE CASCADE,
    position    integer NOT NULL,
    text        text    NOT NULL,
    quote       text    NOT NULL,
    status      text    NOT NULL CHECK (status IN ('confirmado', 'rumor')),
    article_id  bigint  REFERENCES core.article (article_id) ON DELETE SET NULL,
    UNIQUE (delivery_id, position)
);

CREATE INDEX delivery_topic_day ON agent.delivery (topic_id, day);

COMMENT ON TABLE agent.delivery       IS 'Notícia entregue (StoryUpdate): uma por história e dia. Origem da linha do tempo do tópico.';
COMMENT ON TABLE agent.delivered_fact IS 'Fatos novos de uma entrega, com o trecho que os prova e o artigo de onde saiu.';
COMMENT ON COLUMN agent.delivery.prompt_version IS 'Versão do prompt que gerou a entrega (hash), para comparar versões depois.';

-- Regravar um dia troca os fatos da entrega: o agent_rw precisa apagar fatos, e só fatos (não entregas inteiras).
GRANT DELETE ON agent.delivered_fact TO agent_rw;
