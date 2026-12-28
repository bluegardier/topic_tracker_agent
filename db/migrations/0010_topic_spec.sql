-- Ficha do tópico (TopicSpec) no banco (T2, passo 1). Antes ela só existia em evals/t2/topic_specs.toml, e o grafo
-- do dia lia de lá. Agora a conversa de criação grava aqui, e o grafo do dia lê daqui.
--
-- Dois tipos de exclusão, que não se misturam:
--   exclude_terms (já existia): palavras tiradas da BUSCA, mecânico (-"Original Sin" na consulta do Google News);
--   exclusions (nova):          o que parece mas não é, em frases, para a TRIAGEM (LLM) decidir.
-- As buscas por edição continuam em core.topic_query (TopicSpec.queries).

ALTER TABLE core.topic
    ADD COLUMN entities         text[]      NOT NULL DEFAULT '{}',
    ADD COLUMN exclusions       text[]      NOT NULL DEFAULT '{}',
    ADD COLUMN interests        text[]      NOT NULL DEFAULT '{}',
    ADD COLUMN spec_approved_at timestamptz,
    ADD COLUMN spec_origin      text        CHECK (spec_origin IN ('conversa', 'arquivo')),
    ADD CONSTRAINT topic_spec_approved CHECK ((spec_approved_at IS NULL) = (spec_origin IS NULL));

COMMENT ON COLUMN core.topic.entities         IS 'TopicSpec.entities: o que é o tópico (nomes, empresa, pessoas).';
COMMENT ON COLUMN core.topic.exclusions       IS 'TopicSpec.exclusions: o que parece mas não é, em frases, para a triagem. Diferente de exclude_terms (busca).';
COMMENT ON COLUMN core.topic.interests        IS 'TopicSpec.interests: o que mais interessa (sobe a importância; não decide relevância).';
COMMENT ON COLUMN core.topic.spec_approved_at IS 'Quando a ficha foi aprovada. NULL = sem ficha aprovada: o grafo do dia recusa o tópico.';
COMMENT ON COLUMN core.topic.spec_origin      IS 'conversa = aprovada pelo usuário no grafo de conversa; arquivo = importada de evals/t2/topic_specs.toml.';
