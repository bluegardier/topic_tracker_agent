-- Tópicos acompanhados e respostas brutas das fontes.

-- Tópico é configuração do usuário, não dado derivado: é a única tabela de core que não sai de raw.
-- No T0 é criado à mão pela CLI; no T2 nasce de um TopicSpec confirmado.
CREATE TABLE core.topic (
    topic_id      serial      PRIMARY KEY,
    slug          text        NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9_]+$'),
    name          text        NOT NULL,
    request       text,
    search_terms  text[]      NOT NULL CHECK (cardinality(search_terms) > 0),
    exclude_terms text[]      NOT NULL DEFAULT '{}',
    languages     text[]      NOT NULL DEFAULT '{pt,en}' CHECK (cardinality(languages) > 0 AND languages <@ '{pt,en}'),
    active        boolean     NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE  core.topic               IS 'Assunto acompanhado. Configuração do usuário (exceção em core: não é derivado de raw).';
COMMENT ON COLUMN core.topic.request       IS 'Pedido livre original, ex.: "quero acompanhar o reality X: elenco e estreia".';
COMMENT ON COLUMN core.topic.search_terms  IS 'Uma busca por termo, na sintaxe das fontes. Frase entre aspas: "GTA 6".';
COMMENT ON COLUMN core.topic.exclude_terms IS 'Palavras excluídas de todas as buscas (viram -palavra).';
COMMENT ON COLUMN core.topic.languages     IS 'Idiomas buscados: pt (edição Brasil) e/ou en (edição EUA).';

-- Uma linha por requisição a uma fonte de busca. Nunca editada: reprocessar core lê daqui.
CREATE TABLE raw.fetch (
    fetch_id      bigserial   PRIMARY KEY,
    source        text        NOT NULL CHECK (source IN ('google_news', 'gdelt')),
    topic_id      integer     NOT NULL REFERENCES core.topic (topic_id),
    term          text        NOT NULL,
    language      text        NOT NULL CHECK (language IN ('pt', 'en')),
    window_start  timestamptz NOT NULL,
    window_end    timestamptz NOT NULL CHECK (window_end > window_start),
    request_url   text        NOT NULL,
    fetched_at    timestamptz NOT NULL DEFAULT now(),
    http_status   integer,
    body          text,
    error         text
);

CREATE INDEX fetch_window_idx ON raw.fetch (topic_id, source, term, language, window_start);

COMMENT ON TABLE  raw.fetch              IS 'Resposta bruta de uma busca (RSS do Google News ou JSON do GDELT) para um termo, idioma e janela.';
COMMENT ON COLUMN raw.fetch.window_start IS 'Início da janela pedida (UTC). O Google News trata a janela por dia e de forma aproximada.';
COMMENT ON COLUMN raw.fetch.http_status  IS 'Status da última tentativa. NULL = erro de rede.';
COMMENT ON COLUMN raw.fetch.error        IS 'Erro da fonte ou de rede. NULL = resposta válida em body.';

-- Resolução do link do Google News (news.google.com/rss/articles/<id>) para a URL do veículo.
CREATE TABLE raw.gnews_link (
    gn_id           text        PRIMARY KEY,
    resolved_url    text,
    error           text,
    attempts        integer     NOT NULL DEFAULT 1 CHECK (attempts >= 1),
    last_attempt_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((resolved_url IS NULL) <> (error IS NULL))
);

COMMENT ON TABLE raw.gnews_link IS 'Id de artigo do Google News -> URL final do veículo. Resolvido por requisição ao Google (frágil: ver docs/dados/fontes.md).';

-- HTML bruto da página do artigo, usado para extrair o texto.
CREATE TABLE raw.page (
    page_id       bigserial   PRIMARY KEY,
    url           text        NOT NULL,
    final_url     text,
    fetched_at    timestamptz NOT NULL DEFAULT now(),
    http_status   integer,
    content_type  text,
    html          text,
    error         text
);

CREATE INDEX page_url_idx ON raw.page (url, fetched_at DESC);

COMMENT ON TABLE  raw.page       IS 'Download da página do artigo. Fica só no banco local (licença: a entrega mostra resumo + link).';
COMMENT ON COLUMN raw.page.error IS 'robots (proibido pelo robots.txt), network, too_large, not_html ou NULL.';
