"""Agrupamento incremental: rodar em partes dá o mesmo que rodar tudo; o modo líder bate com o leader_cluster."""

import random
from datetime import datetime, timedelta, timezone

import pytest

from tracker.embed import normalize
from tracker.stories.assign import METHODS, Article, StoryState, assign, similarity, story_similarity
from tracker.stories.cluster import leader_cluster

T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
WORDS = ["trailer", "estreia", "elenco", "patch", "evento", "rumor", "temporada", "data", "final", "vazamento"]


def articles(n=60, seed=7):
    rng = random.Random(seed)
    out = []
    for i in range(n):
        title = " ".join(rng.sample(WORDS, 3))
        vec = normalize([rng.random() for _ in range(8)])
        out.append(Article(i, title, T0 + timedelta(hours=rng.randint(0, 24 * 10)), vec))
    return out


def grouping(items, m, cut):
    """{artigo: líder da história}, rodando em duas partes que compartilham o estado das histórias."""
    ordered = sorted(items, key=lambda a: (a.published_at, a.article_id))
    stories: list[StoryState] = []
    out = {}
    for part in (ordered[:cut], ordered[cut:]):
        for art, st, _ in assign(part, stories, m):
            out[art.article_id] = st.leader.article_id
    return out


@pytest.mark.parametrize("method", ["hybrid-v1", "hybrid-v2", "centroid-v1"])
def test_incremental_equals_single_run(method):
    m = METHODS[method]
    items = articles()
    full = grouping(items, m, len(items))
    for cut in (0, 17, 40):
        assert grouping(items, m, cut) == full


def test_leader_mode_matches_leader_cluster():
    m = METHODS["hybrid-v1"]
    items = articles()
    batch = leader_cluster(items, lambda a, b: similarity(m, a, b), m.threshold,
                           lambda a: a.published_at, lambda a: a.article_id, window=m.window)
    assert grouping(items, m, len(items)) == batch
    assert len(set(batch.values())) < len(items)  # houve agrupamento de fato


def test_window_blocks_old_leader():
    m = METHODS["hybrid-v1"]
    v = normalize([1.0, 0.0])
    a = Article(1, "Larian anuncia Divinity", T0, v)
    b = Article(2, "Larian anuncia Divinity", T0 + m.window + timedelta(hours=1), v)
    stories: list[StoryState] = []
    assign([a, b], stories, m)
    assert len(stories) == 2


def test_centroid_window_slides_with_last_article():
    m = METHODS["centroid-v1"]
    v = normalize([1.0, 0.0])
    arts = [Article(i, "Larian anuncia Divinity", T0 + timedelta(hours=60 * i), v) for i in range(4)]  # 0h..180h
    stories: list[StoryState] = []
    assign(arts, stories, m)
    assert len(stories) == 1  # cada artigo chega até 60 h depois do anterior: a história continua aberta


def test_centroid_uses_mean_of_story():
    m = METHODS["centroid-v1"]
    x, y = normalize([1.0, 0.0]), normalize([0.0, 1.0])
    st = StoryState(Article(1, "a", T0, x), T0, [1.0, 1.0])  # soma de x e y: média a 45 graus
    probe = Article(3, "b", T0, y)
    assert story_similarity(m, probe, st) > similarity(m, probe, st.leader)


def test_v2_uses_text_only_when_both_have_it():
    m = METHODS["hybrid-v2"]
    same, other = normalize([1.0, 0.0]), normalize([0.0, 1.0])
    a = Article(1, "x", T0, same, text_vector=same)
    b = Article(2, "y", T0, same, text_vector=other)  # manchetes iguais no sentido, textos diferentes
    c = Article(3, "y", T0, same)                     # sem texto
    assert similarity(m, a, b) < similarity(m, a, c)
    assert similarity(METHODS["hybrid-v1"], a, b) == similarity(METHODS["hybrid-v1"], a, c)  # v1 ignora o texto
