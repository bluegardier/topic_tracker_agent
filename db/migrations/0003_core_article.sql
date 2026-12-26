-- Artigos normalizados e cada aparição deles nas buscas. Derivados de raw pelo tracker.transform.

-- Um artigo por URL canônica (camada 1 do dedup, docs/dedup/camadas.md).
CREATE TABLE core.article (
    article_id        bigserial   PRIMARY KEY,
    canonical_url     text        UNIQUE,
    gn_id             text        UNIQUE,
    url               text        NOT NULL,
    domain            text        NOT NULL,
    source_name       text,
    title             text        NOT NULL,
    description       text,
    language          text        CHECK (language IN ('pt', 'en', 'other')),
    published_at      timestamptz,
    page_published_at date,
    first_seen_at     timestamptz NOT NULL,
    text              text,
    text_status       text        NOT NULL DEFAULT 'pending'
                      CHECK (text_status IN ('pending', 'ok', 'empty', 'http_error', 'blocked_robots', 'not_html', 'network')),
    page_id           bigint      REFERENCES raw.page (page_id),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (canonical_url IS NOT NULL OR gn_id IS NOT NULL)
);

CREATE INDEX article_published_idx ON core.article (published_at);
CREATE INDEX article_text_pending_idx ON core.article (article_id) WHERE text_status = 'pending' AND canonical_url IS NOT NULL;
CREATE INDEX article_unresolved_idx ON core.article (first_seen_at DESC) WHERE canonical_url IS NULL;

COMMENT ON TABLE  core.article                   IS 'Artigo único por URL canônica. Vários veículos com a mesma história continuam artigos diferentes (camadas 2-3, T1).';
COMMENT ON COLUMN core.article.canonical_url     IS 'URL normalizada: sem utm_*/fbclid, sem fragmento, sem www, sem /amp. Chave da camada 1. NULL = link do Google News ainda não resolvido.';
COMMENT ON COLUMN core.article.gn_id             IS 'Id do artigo no Google News: identifica o artigo antes da resolução (medido: 1 gn_id = 1 par domínio+manchete).';
COMMENT ON COLUMN core.article.url               IS 'URL do veículo; enquanto não resolvido, o link do Google News.';
COMMENT ON COLUMN core.article.title             IS 'Manchete sem o sufixo " - Veículo" que o Google News acrescenta.';
COMMENT ON COLUMN core.article.description       IS 'Resumo vindo do feed, quando a fonte traz (Google News quase nunca traz texto útil).';
COMMENT ON COLUMN core.article.language          IS 'Idioma informado pela fonte (edição do Google News ou sourcelang do GDELT).';
COMMENT ON COLUMN core.article.published_at      IS 'Menor pubDate do Google News; sem ele, menor seendate do GDELT (que é quando o GDELT viu, não quando publicou).';
COMMENT ON COLUMN core.article.page_published_at IS 'Data de publicação nos metadados da página (trafilatura), só dia.';
COMMENT ON COLUMN core.article.first_seen_at     IS 'Primeira vez que o artigo apareceu numa busca nossa (menor fetched_at).';
COMMENT ON COLUMN core.article.text              IS 'Texto extraído do HTML. Só uso local (dedup, resumo).';
COMMENT ON COLUMN core.article.text_status       IS 'pending (sem download) | ok | empty (extração vazia ou curta) | http_error | blocked_robots | not_html | network.';

-- Cada item de cada busca. Mostra quem trouxe o artigo, quando e com qual data.
CREATE TABLE core.article_sighting (
    fetch_id              bigint      NOT NULL REFERENCES raw.fetch (fetch_id),
    item_key              text        NOT NULL,
    source                text        NOT NULL CHECK (source IN ('google_news', 'gdelt')),
    topic_id              integer     NOT NULL REFERENCES core.topic (topic_id),
    article_id            bigint      REFERENCES core.article (article_id),
    gn_id                 text,
    reported_url          text        NOT NULL,
    reported_title        text        NOT NULL,
    reported_source       text,
    reported_domain       text,
    reported_published_at timestamptz,
    reported_language     text,
    fetched_at            timestamptz NOT NULL,
    PRIMARY KEY (fetch_id, item_key)
);

CREATE INDEX sighting_article_idx ON core.article_sighting (article_id);
CREATE INDEX sighting_topic_idx ON core.article_sighting (topic_id, article_id);
CREATE INDEX sighting_unlinked_idx ON core.article_sighting (gn_id) WHERE article_id IS NULL;

COMMENT ON TABLE  core.article_sighting            IS 'Um item de uma busca. article_id NULL só até o transform rodar.';
COMMENT ON COLUMN core.article_sighting.item_key   IS 'Chave do item dentro da busca: guid do RSS ou URL no GDELT.';
COMMENT ON COLUMN core.article_sighting.gn_id      IS 'Id do artigo no Google News (só source = google_news).';
COMMENT ON COLUMN core.article_sighting.reported_url IS 'Link como veio da fonte (no Google News, o link do próprio Google).';

-- Artigo × tópico, derivado das aparições.
CREATE VIEW core.v_article_topic AS
SELECT s.topic_id,
       s.article_id,
       min(s.fetched_at)              AS first_seen_at,
       array_agg(DISTINCT s.source)   AS sources
FROM core.article_sighting s
WHERE s.article_id IS NOT NULL
GROUP BY s.topic_id, s.article_id;

COMMENT ON VIEW core.v_article_topic IS 'Quais artigos pertencem a quais tópicos e por quais fontes chegaram.';
