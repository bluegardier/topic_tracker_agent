-- Embeddings dos artigos (T1, camada 3 do dedup: mesma história com outras palavras ou em outra língua).
-- Uma linha por (artigo, modelo, entrada). A entrada começa só pela manchete: o texto completo existe em menos
-- de 10% dos artigos. input_hash evita pagar de novo pelo mesmo texto; se a manchete mudar, o hash muda e o
-- embedding é refeito.
-- Dimensão fixa (768): o HNSW do pgvector exige dimensão fixa; o modelo Gemini aceita output_dimensionality.

CREATE TABLE core.article_embedding (
    article_id  bigint      NOT NULL REFERENCES core.article (article_id) ON DELETE CASCADE,
    model       text        NOT NULL,
    input_kind  text        NOT NULL CHECK (input_kind IN ('title', 'title_text')),
    input_hash  text        NOT NULL,
    embedding   vector(768) NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (article_id, model, input_kind)
);

CREATE INDEX article_embedding_hnsw ON core.article_embedding USING hnsw (embedding vector_cosine_ops);

COMMENT ON TABLE  core.article_embedding            IS 'Embedding de um artigo por modelo e tipo de entrada (manchete ou manchete + texto). Normalizado (norma 1).';
COMMENT ON COLUMN core.article_embedding.input_hash IS 'sha256 de modelo + tipo + texto de entrada; muda quando a manchete muda.';
