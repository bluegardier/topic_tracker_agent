"""Embeddings dos artigos (T1, camada 3): manchete -> vetor de 768 números, guardado em core.article_embedding.

- Só artigos em pt/en (`tracker.golden.items.LANGUAGES`).
- `input_hash` evita pagar de novo pelo mesmo texto; manchete mudou, embedding refeito.
- Vetores normalizados (norma 1): cosseno = produto escalar. Com output_dimensionality menor que o nativo, o
  Gemini não devolve vetor normalizado; normalizar aqui deixa os dois casos iguais.
- O `Embedder` é uma função texto[] -> vetor[]: o Gemini em produção, um falso nos testes.

Uso:
  uv run python -m tracker.cli embed --check               # testa o modelo com 1 texto (precisa GOOGLE_API_KEY)
  uv run python -m tracker.cli embed --topic apex --limit 500
"""

import hashlib
import json
import logging
import math
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector

from core.http.ratelimit import MultiWindowRateLimiter
from tracker.golden.items import LANGUAGES, Item, add_aliases, article_key

log = logging.getLogger(__name__)

MODEL = "gemini-embedding-2-preview"
DIM = 768
TASK_TYPE = "SEMANTIC_SIMILARITY"
BATCH = 100
CHARS_PER_TOKEN = 4  # estimativa grosseira para o relatório de custo; o preço por token fica na doc
SYNTHETIC_CACHE = Path("data/golden/embeddings_sinteticos.json")

Embedder = Callable[[list[str]], list[list[float]]]


def gemini_embedder(model: str = MODEL, dim: int = DIM, task_type: str = TASK_TYPE) -> Embedder:
    import os

    from dotenv import load_dotenv
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    load_dotenv()
    if not os.environ.get("GOOGLE_API_KEY"):
        raise RuntimeError("GOOGLE_API_KEY vazia: preencha no .env (chave do Google AI Studio)")
    client = GoogleGenerativeAIEmbeddings(model=model, task_type=task_type, output_dimensionality=dim)
    return client.embed_documents


def normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        raise ValueError("vetor zerado")
    return [x / norm for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    """Para vetores normalizados."""
    return sum(x * y for x, y in zip(a, b))


def input_text(title: str, text: str | None = None, kind: str = "title") -> str:
    if kind == "title":
        return title.strip()
    return f"{title.strip()}\n\n{(text or '').strip()[:2000]}"


def input_hash(model: str, kind: str, text: str) -> str:
    return hashlib.sha256(f"{model}\x00{kind}\x00{text}".encode()).hexdigest()


def call_with_retry(embedder: Embedder, texts: list[str], limiter: MultiWindowRateLimiter | None,
                    attempts: int = 4, backoff: float = 10.0, sleep: Callable[[float], None] = time.sleep) -> list[list[float]]:
    for attempt in range(1, attempts + 1):
        if limiter:
            limiter.acquire()
        try:
            vectors = embedder(texts)
            if len(vectors) != len(texts):
                raise ValueError(f"{len(vectors)} vetores para {len(texts)} textos")
            return [normalize(v) for v in vectors]
        except Exception as exc:  # erro de rede/cota do provedor: espera e tenta de novo
            if attempt == attempts:
                raise
            wait = backoff * 2 ** (attempt - 1)
            log.warning("embedding falhou (%s), tentativa %d/%d, esperando %.0f s", exc, attempt, attempts, wait)
            if limiter:
                limiter.penalize(wait)
            else:
                sleep(wait)
    raise AssertionError("inalcançável")


def pending(conn: psycopg.Connection, model: str, kind: str, topic_id: int | None, limit: int | None) -> list[tuple[int, str]]:
    """(article_id, texto de entrada) dos artigos sem embedding atual para este modelo e tipo."""
    rows = conn.execute(
        """
        SELECT a.article_id, a.title, a.text, e.input_hash
        FROM core.article a
        LEFT JOIN core.article_embedding e ON e.article_id = a.article_id AND e.model = %(model)s AND e.input_kind = %(kind)s
        WHERE a.language = ANY(%(langs)s) AND coalesce(a.title, '') <> ''
          AND (%(topic)s::int IS NULL OR EXISTS (
                SELECT 1 FROM core.article_sighting s WHERE s.article_id = a.article_id AND s.topic_id = %(topic)s))
        ORDER BY a.article_id
        """,
        {"model": model, "kind": kind, "langs": list(LANGUAGES), "topic": topic_id},
    ).fetchall()
    out = []
    for article_id, title, text, old_hash in rows:
        if kind == "title_text" and not text:
            continue
        inp = input_text(title, text, kind)
        if old_hash != input_hash(model, kind, inp):
            out.append((article_id, inp))
    return out[:limit] if limit else out


def embed_articles(conn: psycopg.Connection, embedder: Embedder, model: str = MODEL, kind: str = "title",
                   topic_id: int | None = None, limit: int | None = None, batch: int = BATCH,
                   limiter: MultiWindowRateLimiter | None = None, commit: bool = True) -> Counter:
    register_vector(conn)
    todo = pending(conn, model, kind, topic_id, limit)
    stats = Counter(pending=len(todo))
    for i in range(0, len(todo), batch):
        chunk = todo[i : i + batch]
        vectors = call_with_retry(embedder, [t for _, t in chunk], limiter)
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO core.article_embedding (article_id, model, input_kind, input_hash, embedding)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (article_id, model, input_kind)
                DO UPDATE SET input_hash = EXCLUDED.input_hash, embedding = EXCLUDED.embedding, created_at = now()
                """,
                [(aid, model, kind, input_hash(model, kind, t), v) for (aid, t), v in zip(chunk, vectors)],
            )
        if commit:
            conn.commit()
        stats["embedded"] += len(chunk)
        stats["chars"] += sum(len(t) for _, t in chunk)
        stats["calls"] += 1
        log.info("embeddings: %d/%d", stats["embedded"], len(todo))
    stats["tokens_est"] = stats["chars"] // CHARS_PER_TOKEN
    return stats


def load_vectors(conn: psycopg.Connection, model: str = MODEL, kind: str = "title") -> dict[str, list[float]]:
    """Chave do golden (gn:/url:, com apelidos) -> vetor."""
    register_vector(conn)
    rows = conn.execute(
        """
        SELECT a.gn_id, a.canonical_url, e.embedding
        FROM core.article_embedding e JOIN core.article a USING (article_id)
        WHERE e.model = %s AND e.input_kind = %s
        """,
        (model, kind),
    ).fetchall()
    vectors = {article_key(gn, url): emb.to_list() for gn, url, emb in rows}
    return add_aliases(conn, vectors)


def synthetic_vectors(items: list[Item], embedder: Embedder | None, model: str = MODEL,
                      cache_path: Path = SYNTHETIC_CACHE) -> dict[str, list[float]]:
    """Vetores dos artigos sintéticos (não estão no banco), com cache em arquivo fora do git."""
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    hashes = {it.key: input_hash(model, "title", input_text(it.title)) for it in items}
    missing = [it for it in items if hashes[it.key] not in cache]
    if missing:
        if embedder is None:
            raise LookupError(f"{len(missing)} sintético(s) sem embedding em cache e sem embedder")
        for it, v in zip(missing, call_with_retry(embedder, [input_text(it.title) for it in missing], None)):
            cache[hashes[it.key]] = v
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache))
    return {it.key: cache[hashes[it.key]] for it in items}
