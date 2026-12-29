-- T3: a página mostra as fontes de cada notícia e marca a "sem verificação" (caminho seguro de falha técnica da
-- novidade, tracker.node_errors). Antes, as fontes só existiam pelos fatos; a entrega sem verificação não tem fatos.

ALTER TABLE agent.delivery
    ADD COLUMN verified           boolean  NOT NULL DEFAULT true,
    ADD COLUMN source_article_ids bigint[] NOT NULL DEFAULT '{}';

COMMENT ON COLUMN agent.delivery.verified           IS 'false = novidade falhou e a entrega traz só as manchetes, sem fatos conferidos.';
COMMENT ON COLUMN agent.delivery.source_article_ids IS 'Artigos citados (StoryUpdate.sources), na ordem.';
