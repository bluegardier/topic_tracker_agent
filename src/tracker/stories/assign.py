"""Agrupamento incremental em histórias, gravado em core.story / core.story_article (T1, camadas 2 e 3).

Cada artigo novo (em ordem de publicação) entra na história aberta mais parecida acima do limiar, ou abre uma.
Dois modos de comparação, versionados em `METHODS`:
- `leader`: compara com o líder (primeiro artigo); janela contada do líder. Mesma regra do `leader_cluster`.
- `centroid`: compara com a média dos vetores da história (e as letras com a manchete do líder); janela contada
  do artigo mais recente. Junta ângulos diferentes do mesmo acontecimento que não se parecem com o líder.

Incremental: a cada rodada só entram artigos sem história; o estado das histórias abertas vem do banco
(`centroid_sum`, `last_article_at`). Rodar em partes dá o mesmo resultado que rodar tudo de uma vez (teste).
`rebuild` apaga as histórias do método e refaz do zero.

Uso:
  uv run python -m tracker.cli stories [--topic apex] [--method centroid-v1] [--rebuild]
  uv run python -m tracker.cli stories-report apex
"""

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector

from tracker.embed import MODEL, cosine, normalize
from tracker.golden.lexical import title_similarity

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Method:
    lexical_weight: float
    threshold: float
    window: timedelta
    model: str = MODEL
    input_kind: str = "title"
    use_text: bool = False  # usa o vetor de manchete + texto quando existe
    mode: str = "leader"    # leader | centroid
    max_span: timedelta | None = None  # teto de duração da história (do líder); evita deriva do centroide


# Escolhidos no golden set do T1 em 2026-12-26 (limiar e peso no dev; holdout medido uma vez):
# hybrid-v1: líder, só manchete (pares: F1 0,79 dev / 0,67 holdout).
# hybrid-v2: líder, manchete + texto quando os dois têm (pares: F1 0,81 / 0,71; B-cubed Divinity holdout 0,80).
# centroid-v1: centroide + janela deslizante. Limiar 0,63 escolhido no bloco dev (B-cubed 0,89); holdout 0,80
#   (P 0,76, R 0,84), contra 0,72 do líder. Limiar sensível: em 0,69 o recall do dev cai de 1,00 para 0,37.
#   Problema: deriva. Sem teto de duração, história coberta todo dia nunca fecha (Traitors: 267 artigos em 4 semanas).
# centroid-v2: v1 + teto de 7 dias a partir do líder. Limiar 0,63 no dev (B-cubed 0,88); holdout 0,79 (P 0,76,
#   R 0,81); mês inteiro do Divinity 0,83 (v1: 0,71), maior história 85 artigos (v1: 130).
METHODS = {
    "hybrid-v1": Method(lexical_weight=0.75, threshold=0.30, window=timedelta(hours=72)),
    "hybrid-v2": Method(lexical_weight=0.25, threshold=0.65, window=timedelta(hours=72), use_text=True),
    "centroid-v1": Method(lexical_weight=0.25, threshold=0.63, window=timedelta(hours=72), use_text=True,
                          mode="centroid"),
    "centroid-v2": Method(lexical_weight=0.25, threshold=0.63, window=timedelta(hours=72), use_text=True,
                          mode="centroid", max_span=timedelta(days=7)),
}
DEFAULT_METHOD = "centroid-v2"


@dataclass(frozen=True)
class Article:
    article_id: int
    title: str
    published_at: datetime
    vector: list[float]
    text_vector: list[float] | None = None


@dataclass
class StoryState:
    leader: Article
    last: datetime
    centroid_sum: list[float] | None = None
    story_id: int | None = None
    members: list[int] = field(default_factory=list)


def vec(m: Method, a: Article) -> list[float]:
    return a.text_vector if m.use_text and a.text_vector is not None else a.vector


def similarity(m: Method, a: Article, b: Article) -> float:
    """Artigo × artigo (modo líder): vetor de texto só quando os dois têm."""
    lex = title_similarity(a.title, b.title)
    if m.use_text and a.text_vector is not None and b.text_vector is not None:
        sem = cosine(a.text_vector, b.text_vector)
    else:
        sem = cosine(a.vector, b.vector)
    return m.lexical_weight * lex + (1 - m.lexical_weight) * sem


def story_similarity(m: Method, a: Article, st: StoryState) -> float:
    if m.mode == "leader":
        return similarity(m, a, st.leader)
    lex = title_similarity(a.title, st.leader.title)
    return m.lexical_weight * lex + (1 - m.lexical_weight) * cosine(vec(m, a), normalize(st.centroid_sum))


def is_open(m: Method, a: Article, st: StoryState) -> bool:
    ref = st.leader.published_at if m.mode == "leader" else st.last
    if m.max_span is not None and a.published_at - st.leader.published_at > m.max_span:
        return False
    return a.published_at - ref <= m.window


def assign(new: list[Article], stories: list[StoryState], m: Method) -> list[tuple[Article, StoryState, float | None]]:
    """Distribui os artigos novos; atualiza `stories` (acrescenta as novas). Devolve (artigo, história, similaridade;
    None quando o artigo abriu a história)."""
    out = []
    for it in sorted(new, key=lambda a: (a.published_at, a.article_id)):
        best, best_sim = None, m.threshold
        for st in stories:
            if not is_open(m, it, st):
                continue
            s = story_similarity(m, it, st)
            if s >= best_sim:
                best, best_sim = st, s
        if best is None:
            best = StoryState(it, it.published_at, list(vec(m, it)) if m.mode == "centroid" else None)
            stories.append(best)
            out.append((it, best, None))
        else:
            best.last = max(best.last, it.published_at)
            if m.mode == "centroid":
                best.centroid_sum = [x + y for x, y in zip(best.centroid_sum, vec(m, it))]
            out.append((it, best, best_sim))
        best.members.append(it.article_id)
    return out


def _articles(conn: psycopg.Connection, topic_id: int, m: Method, method: str, assigned: bool | None,
              ids: list[int] | None = None) -> list[Article]:
    cond = "" if assigned is None else f"""AND {'' if assigned else 'NOT '}EXISTS (
                SELECT 1 FROM core.story_article sa
                WHERE sa.article_id = a.article_id AND sa.topic_id = %(topic)s AND sa.method = %(method)s)"""
    rows = conn.execute(
        f"""
        SELECT a.article_id, a.title, a.published_at, e.embedding, t.embedding
        FROM core.article a
        JOIN core.article_embedding e ON e.article_id = a.article_id AND e.model = %(model)s AND e.input_kind = %(kind)s
        LEFT JOIN core.article_embedding t ON %(use_text)s AND t.article_id = a.article_id AND t.model = %(model)s
                                           AND t.input_kind = 'title_text'
        WHERE a.published_at IS NOT NULL
          AND EXISTS (SELECT 1 FROM core.article_sighting s WHERE s.article_id = a.article_id AND s.topic_id = %(topic)s)
          AND (%(ids)s::bigint[] IS NULL OR a.article_id = ANY(%(ids)s))
          {cond}
        """,
        {"model": m.model, "kind": m.input_kind, "topic": topic_id, "method": method, "use_text": m.use_text,
         "ids": ids},
    ).fetchall()
    return [Article(aid, title, pub, emb.to_list(), tv.to_list() if tv is not None else None)
            for aid, title, pub, emb, tv in rows]


def _open_stories(conn: psycopg.Connection, topic_id: int, m: Method, method: str, oldest: datetime) -> list[StoryState]:
    """Histórias gravadas que ainda podem receber um artigo publicado a partir de `oldest`."""
    ref = "started_at" if m.mode == "leader" else "last_article_at"
    rows = conn.execute(
        f"""
        SELECT story_id, leader_article_id, last_article_at, centroid_sum FROM core.story
        WHERE topic_id = %s AND method = %s AND {ref} >= %s
        """,
        (topic_id, method, oldest - m.window),
    ).fetchall()
    leaders = {a.article_id: a for a in _articles(conn, topic_id, m, method, None, [r[1] for r in rows])}
    return [StoryState(leaders[lid], last, cs.to_list() if cs is not None else None, sid)
            for sid, lid, last, cs in rows if lid in leaders]


def assign_topic(conn: psycopg.Connection, topic_id: int, method: str = DEFAULT_METHOD, rebuild: bool = False,
                 commit: bool = True) -> Counter:
    m = METHODS[method]
    register_vector(conn)
    stats: Counter = Counter()
    if rebuild:
        stats["deleted"] = conn.execute("DELETE FROM core.story WHERE topic_id = %s AND method = %s",
                                        (topic_id, method)).rowcount
    new = _articles(conn, topic_id, m, method, assigned=False)
    stats["missing_embedding"] = conn.execute(
        """
        SELECT count(*) FROM core.article a
        WHERE EXISTS (SELECT 1 FROM core.article_sighting s WHERE s.article_id = a.article_id AND s.topic_id = %s)
          AND NOT EXISTS (SELECT 1 FROM core.article_embedding e WHERE e.article_id = a.article_id AND e.model = %s
                          AND e.input_kind = %s)
        """,
        (topic_id, m.model, m.input_kind),
    ).fetchone()[0]
    if new:
        stories = _open_stories(conn, topic_id, m, method, min(a.published_at for a in new))
        touched: dict[int, StoryState] = {}
        for art, st, sim in assign(new, stories, m):
            if st.story_id is None:
                (st.story_id,) = conn.execute(
                    """
                    INSERT INTO core.story (topic_id, method, leader_article_id, started_at, last_article_at)
                    VALUES (%s, %s, %s, %s, %s) RETURNING story_id
                    """,
                    (topic_id, method, art.article_id, art.published_at, art.published_at),
                ).fetchone()
                stats["new_story"] += 1
            else:
                stats["joined"] += 1
            touched[st.story_id] = st
            conn.execute(
                """
                INSERT INTO core.story_article (story_id, article_id, topic_id, method, similarity)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (st.story_id, art.article_id, topic_id, method, sim),
            )
        if m.mode == "centroid":
            with conn.cursor() as cur:
                cur.executemany("UPDATE core.story SET centroid_sum = %s WHERE story_id = %s",
                                [(Vector(st.centroid_sum), sid) for sid, st in touched.items()])
    _refresh_counts(conn, topic_id, method)
    if commit:
        conn.commit()
    return stats


def _refresh_counts(conn: psycopg.Connection, topic_id: int, method: str) -> None:
    """Recalcula tamanho e último artigo a partir de story_article (artigo fundido pelo resolve some em cascata)."""
    conn.execute(
        """
        UPDATE core.story s SET n_articles = agg.n, last_article_at = agg.last
        FROM (SELECT sa.story_id, count(*) AS n, max(a.published_at) AS last
              FROM core.story_article sa JOIN core.article a USING (article_id)
              WHERE sa.topic_id = %(t)s AND sa.method = %(m)s GROUP BY sa.story_id) agg
        WHERE agg.story_id = s.story_id
        """,
        {"t": topic_id, "m": method},
    )


def story_report(conn: psycopg.Connection, topic_id: int, slug: str, method: str = DEFAULT_METHOD, top: int = 15) -> str:
    sizes = [r[0] for r in conn.execute(
        "SELECT n_articles FROM core.story WHERE topic_id = %s AND method = %s", (topic_id, method)).fetchall()]
    if not sizes:
        return f"# Histórias de {slug} ({method}): nenhuma. Rode `tracker.cli stories --topic {slug}`."
    n_art = sum(sizes)
    dist = Counter("1" if s == 1 else "2-4" if s <= 4 else "5-19" if s <= 19 else "20+" for s in sizes)
    lines = [f"# Histórias de {slug} ({method}) — {datetime.now():%Y-%m-%d %H:%M}",
             f"{len(sizes)} histórias para {n_art} artigos ({n_art / len(sizes):.2f} artigos por história)",
             "tamanho: " + ", ".join(f"{k}: {dist[k]}" for k in ("1", "2-4", "5-19", "20+")),
             "", f"## {top} maiores (líder = primeiro artigo)"]
    for n, started, last, title in conn.execute(
        """
        SELECT s.n_articles, s.started_at, s.last_article_at, a.title
        FROM core.story s JOIN core.article a ON a.article_id = s.leader_article_id
        WHERE s.topic_id = %s AND s.method = %s ORDER BY s.n_articles DESC, s.started_at LIMIT %s
        """,
        (topic_id, method, top),
    ).fetchall():
        lines.append(f"{n:4d}  {started:%d/%m}–{last:%d/%m}  {title[:110]}")
    return "\n".join(lines)
