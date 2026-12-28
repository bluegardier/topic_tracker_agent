"""Fluxo raw -> core no Postgres local, dentro de uma transação desfeita no fim (não deixa lixo no banco)."""

from datetime import datetime, timezone
from pathlib import Path

import psycopg
import pytest

from core.db.settings import DbSettings
from tracker.collect import Window, window_done
from tracker.embed import DIM, embed_articles, load_vectors, pending
from tracker.resolve import pending_ids, save
from tracker.topics import add_topic, delete_editions, delete_topic, get_topic
from tracker.transform import transform

FIXTURES = Path(__file__).parent / "fixtures"
WINDOW = Window(datetime(2026, 12, 11).date())


@pytest.fixture
def conn():
    try:
        c = psycopg.connect(DbSettings().conninfo("ingestor_rw"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    try:
        yield c
    finally:
        c.rollback()
        c.close()


def insert_fetch(conn, topic_id, source, body, fetched_at=datetime(2026, 12, 12, 1, tzinfo=timezone.utc), edition="pt"):
    (fid,) = conn.execute(
        """
        INSERT INTO raw.fetch (source, topic_id, term, edition, window_start, window_end, request_url,
                               fetched_at, http_status, body)
        VALUES (%s, %s, 'x', %s, %s, %s, 'https://teste', %s, 200, %s) RETURNING fetch_id
        """,
        (source, topic_id, edition, WINDOW.start, WINDOW.end, fetched_at, body),
    ).fetchone()
    return fid


def topic_counts(conn, topic_id):
    """(aparições, aparições ligadas, artigos distintos, artigos com URL) só do tópico do teste.

    O transform processa tudo que está pendente no banco, inclusive dados reais de uma coleta em andamento;
    por isso o teste olha o estado do próprio tópico, não os contadores globais do transform."""
    return conn.execute(
        """
        SELECT count(*), count(s.article_id), count(DISTINCT s.article_id), count(DISTINCT a.canonical_url)
        FROM core.article_sighting s LEFT JOIN core.article a USING (article_id) WHERE s.topic_id = %s
        """,
        (topic_id,),
    ).fetchone()


def test_flow_dedups_by_canonical_url_and_is_idempotent(conn):
    topic = add_topic(conn, "teste_transform", "Reality Exemplo", [("pt", '"Reality Exemplo"')])
    insert_fetch(conn, topic.topic_id, "google_news", (FIXTURES / "google_news.xml").read_text())
    insert_fetch(conn, topic.topic_id, "gdelt", (FIXTURES / "gdelt.json").read_text())

    transform(conn, commit=False)
    assert topic_counts(conn, topic.topic_id) == (4, 4, 4, 2)  # Google entra pelo gn_id, ainda sem URL

    assert set(pending_ids(conn, 10, topic.topic_id)) == {"CBMiAAA111", "CBMiBBB222"}
    # a matéria do Google é a mesma do GDELT (lá com utm_source e www); a outra resolução falhou
    save(conn, "CBMiAAA111", "https://portalum.example/tv/reality-exemplo-estreia", None, commit=False)
    save(conn, "CBMiBBB222", None, "batchexecute: http 500", commit=False)

    transform(conn, commit=False)
    assert topic_counts(conn, topic.topic_id) == (4, 4, 3, 2)  # o artigo do Google foi fundido no do GDELT

    rows = conn.execute(
        """
        SELECT a.canonical_url, a.gn_id, a.source_name, a.published_at, array_agg(s.source ORDER BY s.source)
        FROM core.article a JOIN core.article_sighting s USING (article_id)
        WHERE s.topic_id = %s GROUP BY a.article_id ORDER BY a.canonical_url NULLS LAST
        """,
        (topic.topic_id,),
    ).fetchall()
    assert len(rows) == 3
    merged = rows[1] if "portalum" in (rows[1][0] or "") else rows[0]
    assert merged[0] == "https://portalum.example/tv/reality-exemplo-estreia"
    assert merged[1] == "CBMiAAA111"
    assert merged[4] == ["gdelt", "google_news"]
    assert merged[2] == "Portal Um"  # nome do veículo vem do Google News
    assert merged[3] == datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)  # pubDate do Google, não seendate
    unresolved = rows[2]
    assert unresolved[0] is None and unresolved[1] == "CBMiBBB222"

    # id que falhou continua pendente até o limite de tentativas; o resolvido sai da fila
    assert pending_ids(conn, 10, topic.topic_id) == ["CBMiBBB222"]

    transform(conn, full=True, commit=False)
    assert topic_counts(conn, topic.topic_id) == (4, 4, 3, 2)  # reprocessar tudo não duplica


def test_resolution_without_other_source_sets_url(conn):
    topic = add_topic(conn, "teste_resolve", "Reality Exemplo", [("pt", '"Reality Exemplo"')])
    insert_fetch(conn, topic.topic_id, "google_news", (FIXTURES / "google_news.xml").read_text())
    transform(conn, commit=False)
    save(conn, "CBMiBBB222", "https://www.revistadois.example/elenco?utm_campaign=x", None, commit=False)
    transform(conn, commit=False)
    row = conn.execute("SELECT canonical_url, domain FROM core.article WHERE gn_id = 'CBMiBBB222'").fetchone()
    assert row == ("https://revistadois.example/elenco", "revistadois.example")


def test_window_done_only_for_closed_valid_windows(conn):
    topic = add_topic(conn, "teste_window", "Janela", [("pt", "x")])
    assert not window_done(conn, "gdelt", topic.topic_id, "x", "pt", WINDOW)
    insert_fetch(conn, topic.topic_id, "gdelt", "{}", fetched_at=datetime(2026, 12, 11, 12, tzinfo=timezone.utc))
    assert not window_done(conn, "gdelt", topic.topic_id, "x", "pt", WINDOW)  # coletada com a janela aberta
    insert_fetch(conn, topic.topic_id, "gdelt", "{}")
    assert window_done(conn, "gdelt", topic.topic_id, "x", "pt", WINDOW)


def test_agent_ro_cannot_read_raw():
    try:
        c = psycopg.connect(DbSettings().conninfo("agent_ro"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    with c:
        c.execute("SELECT count(*) FROM core.article")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT count(*) FROM raw.fetch")


def test_topic_queries_roundtrip_and_delete(conn):
    queries = [("pt", '"Apex Legends"'), ("ja", '"Apex Legends"'), ("ja", "エーペックスレジェンズ"), ("zh-tw", '"Apex英雄"')]
    topic = add_topic(conn, "teste_apex", "Apex", queries, ["leak"])
    assert sorted(topic.queries) == sorted(queries)
    assert topic.editions == ["ja", "pt", "zh-tw"]
    # recriar substitui as buscas
    assert add_topic(conn, "teste_apex", "Apex", [("en", "x")]).queries == [("en", "x")]

    insert_fetch(conn, topic.topic_id, "google_news", (FIXTURES / "google_news.xml").read_text())
    transform(conn, commit=False)
    counts = delete_topic(conn, "teste_apex")
    assert counts["fetches"] == 1 and counts["sightings"] == 2 and counts["articles"] == 2
    with pytest.raises(LookupError):
        get_topic(conn, "teste_apex")


def test_delete_editions_keeps_articles_seen_elsewhere(conn):
    """Os dois artigos aparecem em ja (primeiro) e o primeiro também em en (depois): só o segundo some."""
    topic = add_topic(conn, "teste_edicoes", "Edições", [("ja", "x"), ("en", "x")])
    xml = (FIXTURES / "google_news.xml").read_text()
    insert_fetch(conn, topic.topic_id, "google_news", xml, edition="ja")
    only_first = xml.split("<item>")[0] + "<item>" + xml.split("<item>")[1].split("</item>")[0] + "</item></channel></rss>"
    insert_fetch(conn, topic.topic_id, "google_news", only_first,
                 fetched_at=datetime(2026, 12, 12, 2, tzinfo=timezone.utc), edition="en")
    transform(conn, commit=False)
    langs = dict(conn.execute("SELECT gn_id, language FROM core.article WHERE gn_id IN ('CBMiAAA111', 'CBMiBBB222')"))
    assert langs == {"CBMiAAA111": "ja", "CBMiBBB222": "ja"}

    counts = delete_editions(conn, ["ja"])
    assert counts["articles"] >= 1 and counts["queries"] >= 1
    transform(conn, commit=False)
    langs = dict(conn.execute("SELECT gn_id, language FROM core.article WHERE gn_id IN ('CBMiAAA111', 'CBMiBBB222')"))
    assert langs == {"CBMiAAA111": "en"}
    assert get_topic(conn, "teste_edicoes").queries == [("en", "x")]


def fake_embedder(texts):
    return [[float((hash(t) >> i) % 7) + 1 for i in range(DIM)] for t in texts]


def test_embed_articles_is_incremental(conn):
    topic = add_topic(conn, "teste_embed", "Reality Exemplo", [("pt", '"Reality Exemplo"')])
    insert_fetch(conn, topic.topic_id, "google_news", (FIXTURES / "google_news.xml").read_text())
    transform(conn, commit=False)
    stats = embed_articles(conn, fake_embedder, model="fake", topic_id=topic.topic_id, commit=False)
    assert stats["embedded"] == 2 and stats["calls"] == 1
    assert pending(conn, "fake", "title", topic.topic_id, None) == []
    vectors = load_vectors(conn, "fake")
    assert len(vectors["gn:CBMiAAA111"]) == DIM
    # manchete mudou: o embedding fica velho e volta para a fila
    conn.execute("UPDATE core.article SET title = 'Outra manchete' WHERE gn_id = 'CBMiAAA111'")
    assert len(pending(conn, "fake", "title", topic.topic_id, None)) == 1


def test_assign_topic_is_idempotent(conn):
    from tracker.stories.assign import assign_topic

    topic = add_topic(conn, "teste_historias", "Reality Exemplo", [("pt", '"Reality Exemplo"')])
    insert_fetch(conn, topic.topic_id, "google_news", (FIXTURES / "google_news.xml").read_text())
    transform(conn, commit=False)
    embed_articles(conn, fake_embedder, topic_id=topic.topic_id, commit=False)  # modelo padrão: o método usa ele
    first = assign_topic(conn, topic.topic_id, commit=False)
    assert first["new_story"] + first["joined"] == 2
    assert assign_topic(conn, topic.topic_id, commit=False)["new_story"] == 0  # nada novo
    total = conn.execute("SELECT sum(n_articles) FROM core.story WHERE topic_id = %s", (topic.topic_id,)).fetchone()[0]
    assert total == 2
    again = assign_topic(conn, topic.topic_id, rebuild=True, commit=False)
    assert again["new_story"] == first["new_story"]


def test_steam_official_article_gets_feed_text(conn):
    from tracker.topics import add_official_source

    topic = add_topic(conn, "teste_steam", "Jogo Exemplo", [("en", '"Jogo Exemplo"')])
    topic = add_official_source(conn, "teste_steam", "steam", "1172470")
    assert topic.official == [("steam", "1172470")]
    insert_fetch(conn, topic.topic_id, "steam", (FIXTURES / "steam.json").read_text(), edition="en")
    transform(conn, commit=False)
    transform(conn, commit=False)  # idempotente
    rows = conn.execute(
        """
        SELECT a.official, a.text_status, a.language, a.domain, left(a.text, 6)
        FROM core.article a JOIN core.v_article_topic v USING (article_id) WHERE v.topic_id = %s
        """,
        (topic.topic_id,),
    ).fetchall()
    assert rows == [(True, "feed", "en", "store.steampowered.com", "FIXED:")]
