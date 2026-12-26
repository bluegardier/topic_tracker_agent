-- Buscas por edição do Google News e mais idiomas.
-- Por quê: o termo muda com o idioma (Divinity em chinês sai como 神諭 ou 神界; Apex em japonês como
-- エーペックスレジェンズ) e o mesmo idioma tem edições diferentes (en = EUA, en-gb = Reino Unido).
-- Edição = idioma de 2 letras, com região opcional: pt, en, en-gb, ja, zh-tw.

CREATE TABLE core.topic_query (
    topic_id  integer NOT NULL REFERENCES core.topic (topic_id) ON DELETE CASCADE,
    edition   text    NOT NULL CHECK (edition ~ '^[a-z]{2}(-[a-z]{2})?$'),
    term      text    NOT NULL CHECK (length(trim(term)) > 0),
    PRIMARY KEY (topic_id, edition, term)
);

COMMENT ON TABLE  core.topic_query         IS 'Uma busca do tópico: termo numa edição. Substitui topic.search_terms × topic.languages.';
COMMENT ON COLUMN core.topic_query.edition IS 'Edição do Google News: pt (Brasil), en (EUA), en-gb, ja, zh-tw, ... (lista em tracker.sources.google_news.EDITIONS).';
COMMENT ON COLUMN core.topic_query.term    IS 'Termo na sintaxe da fonte. Frase entre aspas: "Apex Legends".';

INSERT INTO core.topic_query (topic_id, edition, term)
SELECT t.topic_id, l, s FROM core.topic t, unnest(t.languages) l, unnest(t.search_terms) s;

ALTER TABLE core.topic DROP COLUMN search_terms, DROP COLUMN languages;

ALTER TABLE raw.fetch RENAME COLUMN language TO edition;
ALTER TABLE raw.fetch DROP CONSTRAINT fetch_language_check;
ALTER TABLE raw.fetch ADD CONSTRAINT fetch_edition_check CHECK (edition ~ '^[a-z]{2}(-[a-z]{2})?$');
COMMENT ON COLUMN raw.fetch.edition IS 'Edição buscada (ver core.topic_query.edition).';

ALTER TABLE core.article DROP CONSTRAINT article_language_check;
ALTER TABLE core.article ADD CONSTRAINT article_language_check CHECK (language ~ '^[a-z]{2}$' OR language = 'other');
COMMENT ON COLUMN core.article.language IS 'Idioma (2 letras) da edição do Google News ou do sourcelang do GDELT; other = fora da lista.';
