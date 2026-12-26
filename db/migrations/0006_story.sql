-- Histórias (T1): grupos de artigos sobre o mesmo acontecimento, por tópico e por método de agrupamento.
-- Agrupamento incremental por líder: artigo novo é comparado com o líder (primeiro artigo) das histórias do mesmo
-- tópico abertas na janela; entra na mais parecida acima do limiar ou abre uma nova.
-- method versiona a regra (ex.: hybrid-v1 = 0,75 letras + 0,25 embedding, limiar 0,30): trocar a regra cria
-- outro conjunto de histórias, sem apagar o anterior, e os dois podem ser comparados.

CREATE TABLE core.story (
    story_id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    topic_id          integer     NOT NULL REFERENCES core.topic (topic_id) ON DELETE CASCADE,
    method            text        NOT NULL,
    leader_article_id bigint      NOT NULL REFERENCES core.article (article_id) ON DELETE CASCADE,
    started_at        timestamptz NOT NULL,
    last_article_at   timestamptz NOT NULL,
    n_articles        integer     NOT NULL DEFAULT 1,
    created_at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (topic_id, method, leader_article_id)
);

CREATE TABLE core.story_article (
    story_id    bigint      NOT NULL REFERENCES core.story (story_id) ON DELETE CASCADE,
    article_id  bigint      NOT NULL REFERENCES core.article (article_id) ON DELETE CASCADE,
    topic_id    integer     NOT NULL REFERENCES core.topic (topic_id) ON DELETE CASCADE,
    method      text        NOT NULL,
    similarity  real,
    assigned_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (story_id, article_id),
    UNIQUE (topic_id, method, article_id)
);

CREATE INDEX story_topic_method_time ON core.story (topic_id, method, started_at);

COMMENT ON TABLE  core.story               IS 'História: artigos do mesmo acontecimento num tópico, segundo um método de agrupamento.';
COMMENT ON COLUMN core.story.method        IS 'Regra que gerou a história (tracker.stories.assign.METHODS), ex.: hybrid-v1.';
COMMENT ON COLUMN core.story.started_at    IS 'published_at do líder; a janela de entrada conta a partir daqui.';
COMMENT ON COLUMN core.story_article.similarity IS 'Similaridade com o líder no momento da entrada (NULL no próprio líder).';
