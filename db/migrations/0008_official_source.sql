-- Fontes oficiais por tópico (2026-12-28). Primeira: notícias da Steam (avisos da própria produtora),
-- que trazem as notas de patch do Apex com o texto completo. A imprensa não cobre todo patch.

CREATE TABLE core.topic_source (
    topic_id  integer NOT NULL REFERENCES core.topic (topic_id) ON DELETE CASCADE,
    source    text    NOT NULL CHECK (source IN ('steam')),
    ref       text    NOT NULL CHECK (length(trim(ref)) > 0),
    PRIMARY KEY (topic_id, source, ref)
);

COMMENT ON TABLE  core.topic_source     IS 'Fonte oficial de um tópico (não é busca): o que a empresa, emissora ou produtora publica.';
COMMENT ON COLUMN core.topic_source.ref IS 'Identificador na fonte. steam: appid (Apex Legends = 1172470).';

ALTER TABLE raw.fetch DROP CONSTRAINT fetch_source_check;
ALTER TABLE raw.fetch ADD CONSTRAINT fetch_source_check CHECK (source IN ('google_news', 'gdelt', 'steam'));
COMMENT ON COLUMN raw.fetch.term IS 'Termo buscado; nas fontes oficiais, o ref (ex.: appid da Steam).';

ALTER TABLE core.article_sighting DROP CONSTRAINT article_sighting_source_check;
ALTER TABLE core.article_sighting ADD CONSTRAINT article_sighting_source_check
    CHECK (source IN ('google_news', 'gdelt', 'steam'));
ALTER TABLE core.article_sighting ADD COLUMN reported_text text;
COMMENT ON COLUMN core.article_sighting.reported_text IS 'Texto completo quando a fonte já traz (Steam). Limpo de BBCode.';

ALTER TABLE core.article DROP CONSTRAINT article_text_status_check;
ALTER TABLE core.article ADD CONSTRAINT article_text_status_check
    CHECK (text_status IN ('pending', 'ok', 'empty', 'http_error', 'blocked_robots', 'not_html', 'network', 'feed'));
COMMENT ON COLUMN core.article.text_status IS 'pending (sem download) | ok | empty | http_error | blocked_robots | not_html | network | feed (texto veio da própria fonte, sem baixar página).';

ALTER TABLE core.article ADD COLUMN official boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN core.article.official IS 'Veio de uma fonte oficial (core.topic_source). Fato dito aqui é confirmado.';
