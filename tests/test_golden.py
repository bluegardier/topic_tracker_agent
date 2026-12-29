import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
import pytest

from core.db.settings import DbSettings
from tracker.golden.categories import CATEGORIES, LABELS, evaluate, load_cases, rules
from tracker.golden.items import Item, load_real, load_synthetic
from tracker.golden.lexical import ngrams, title_similarity
from tracker.golden.sample import hooks, stratum_of
from tracker.golden.score import PRF, bcubed, load_blocks, load_pairs
from tracker.stories.cluster import leader_cluster

EVALS = Path(__file__).parent.parent / "evals" / "t1"
T0 = datetime(2026, 12, 14, tzinfo=timezone.utc)


def item(key, title, lang="en", hours=0, topic="divinity"):
    return Item(key, topic, title, lang, T0 + timedelta(hours=hours))


def test_lexical_latin_and_cjk():
    assert title_similarity("Larian confirma Divinity", "Larian confirma Divinity!") == 1.0
    assert title_similarity("Patch 27.1 nerfs Wraith", "Something else entirely") < 0.1
    # chinês/japonês: 2-gramas de caracteres (sem espaços entre palavras)
    assert all(len(g) == 2 for g in ngrams("拉瑞安確認《神諭》"))
    assert title_similarity("拉瑞安確認《神諭》登陸 PS5", "拉瑞安確認《神諭》登陸PS5") > 0.8


def test_hooks_and_strata():
    a = item("a", "Divinity gameplay at PAX East 2027", "en")
    b = item("b", "『Divinity』PAX East 2027で公開", "ja")
    c = item("c", "拉瑞安新作《神諭》", "zh")
    assert {"east", "2027"} <= hooks(a.title) & hooks(b.title)  # gancho: número ou palavra latina com 4+ letras
    assert stratum_of(0.1, a, b) == "idiomas"
    assert stratum_of(0.0, a, c) == "idiomas_sem_gancho"
    assert stratum_of(0.6, a, item("d", "x", "en")) == "alta"


def test_leader_cluster_compares_with_leader_and_window():
    items = [item("a", "a b c d", hours=0), item("b", "a b c d e", hours=1), item("c", "x y z", hours=2),
             item("d", "a b c d", hours=100)]  # fora da janela de 72 h do líder
    out = leader_cluster(items, lambda x, y: title_similarity(x.title, y.title), 0.5,
                         lambda x: x.published_at, lambda x: x.key)
    assert out == {"a": "a", "b": "a", "c": "c", "d": "d"}


def test_bcubed_and_prf():
    gold = {"a": 1, "b": 1, "c": 2}
    assert bcubed(gold, {"a": "x", "b": "x", "c": "y"}) == (1.0, 1.0, 1.0)
    p, r, _ = bcubed(gold, {"a": "x", "b": "y", "c": "z"})
    assert p == 1.0 and r == pytest.approx((0.5 + 0.5 + 1) / 3)
    m = PRF()
    for gold_v, pred in [(True, True), (True, False), (False, True), (False, False)]:
        m.add(gold_v, pred)
    assert (m.precision, m.recall) == (0.5, 0.5)


def test_golden_files_are_consistent():
    pairs = load_pairs(EVALS / "pares.toml")
    assert len({p.id for p in pairs}) == len(pairs)
    synthetic = load_synthetic(EVALS / "sinteticos.toml")
    for p in pairs:
        if p.stratum == "sintetico":
            assert p.a in synthetic and p.b in synthetic
    blocks = load_blocks(EVALS / "clusters.toml")
    for b in blocks:
        keys = [k for members in b.stories.values() for k in members]
        assert len(keys) == len(set(keys)), f"artigo em duas histórias no bloco {b.id}"
    assert any(b.holdout for b in blocks) and any(not b.holdout for b in blocks)
    # o holdout existe em todo tópico
    assert {p.topic for p in pairs if p.holdout} == {p.topic for p in pairs}


def test_real_keys_resolve_in_db():
    try:
        conn = psycopg.connect(DbSettings().conninfo("agent_ro"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    with conn:
        items = load_real(conn)
    if not items:
        pytest.skip("banco sem coleta (golden set depende do backfill)")
    keys = {k for p in load_pairs(EVALS / "pares.toml") if p.stratum != "sintetico" for k in (p.a, p.b)}
    for b in load_blocks(EVALS / "clusters.toml"):
        keys |= {k for members in b.stories.values() for k in members}
    missing = [k for k in keys if k not in items]
    assert not missing, f"{len(missing)} chave(s) sem artigo, ex.: {missing[:2]}"
    data = tomllib.loads((EVALS / "clusters.toml").read_text(encoding="utf-8"))
    assert sum(len(s["members"]) for b in data["block"] for s in b["story"]) == 212  # só pt e en


def test_category_rules_and_metrics():
    assert rules(["10 best Fuse skins in Apex Legends"]) == "misc"
    assert rules(["Leak suggests 3rd person mode coming to Apex Legends"]) == "rumor"
    assert rules(["Larian confirma Divinity para PS5"]) == "oficial"  # sem regra: FALLBACK
    assert rules(["Apex patch notes", "Apex patch is live", "10 best skins"]) == "patch_notes"  # voto da maioria
    assert rules(["Evento Winter Express já disponível"]) == "andamento"
    assert rules(["Apex Tier List after nerfs"]) == "misc"  # lista vence patch
    s = evaluate(["misc", "misc", "rumor"], ["misc", "rumor", "rumor"])
    assert s.accuracy == 2 / 3
    assert s.per_class["misc"][:2] == (1.0, 0.5) and s.per_class["rumor"][:2] == (0.5, 1.0)
    assert s.macro_f1 == (2 / 3 + 2 / 3) / 2  # só categorias presentes no ouro entram na média


def test_category_labels_are_consistent():
    data = tomllib.loads((EVALS.parent / "t2" / "categorias.toml").read_text(encoding="utf-8"))["article"]
    assert len({a["key"] for a in data}) == len(data)
    for a in data:
        assert a["relevant"] == ("category" in a), a["key"]
        assert a.get("category", "oficial") in CATEGORIES
        assert a["sampled"] in ("aleatorio", "dirigido", "oficial")
    stories = tomllib.loads((EVALS / "clusters.toml").read_text(encoding="utf-8"))["block"]
    for b in stories:
        for st in b["story"]:
            assert st.get("category", "oficial") in CATEGORIES
            if not st["relevant"]:
                assert "category" not in st


def test_category_cases_resolve_in_db():
    try:
        conn = psycopg.connect(DbSettings().conninfo("agent_ro"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    with conn:
        items = load_real(conn)
    if not items:
        pytest.skip("banco sem coleta")
    cases = load_cases(items, Path(__file__).parent.parent / LABELS, EVALS / "clusters.toml")
    assert cases and all(c.titles for c in cases)


def test_review_merge_appends_only_marked(tmp_path):
    from tracker.golden.review import merge

    pares = tmp_path / "pares.toml"
    pares.write_text('[[pair]]\nid = "p001"\ntopic = "x"\nstratum = "alta"\na = "gn:A"\nb = "gn:B"\n'
                     'same_story = true\nholdout = false\ntags = []\n', encoding="utf-8")
    review = tmp_path / "rev.toml"
    rows = []
    for i, (a, b, mark) in enumerate([("gn:A", "gn:B", "s"), ("gn:C", "gn:D", "n"), ("gn:E", "gn:F", "")], 1):
        rows.append(f'[[pair]]\nid = "r{i:03d}"\ntopic = "x"\nband = "acima"\nsimilarity = 0.3\na = "{a}"\nb = "{b}"\n'
                    f'a_title = "t"\nb_title = "t"\na_meta = "pt 2026-12-01 00:00 X"\nb_meta = "en 2026-12-01 00:00 Y"\n'
                    f'same_story = "{mark}"\nnotes = ""\n')
    review.write_text("\n".join(rows), encoding="utf-8")
    assert merge(review, pares) == 1  # A-B já existe; E-F não foi marcado
    pairs = load_pairs(pares)
    assert [(p.a, p.b, p.same_story, p.stratum, p.tags) for p in pairs[1:]] == [("gn:C", "gn:D", False, "revisao", ("cross_lang",))]


def test_novelty_golden_is_consistent():
    from tracker.golden.novelty import check, load, synthetic_items

    g = load(EVALS.parent / "t2" / "novidade.toml", EVALS.parent / "t2" / "novidade_sinteticos.toml")
    assert not check(g)
    syn = synthetic_items(EVALS.parent / "t2" / "novidade_sinteticos.toml")
    assert all(k in syn for c in g.cases if c.synthetic for k in c.articles)
    assert 0.15 <= sum(c.holdout for c in g.cases) / len(g.cases) <= 0.25
    assert {c.novelty for c in g.cases if c.holdout} == {"new", "update", "repeat"}


def test_novelty_timeline_is_teacher_forced():
    from tracker.golden.novelty import Case, Fact, Golden, check

    def case(cid, day, novelty, facts=()):
        return Case(cid, "t", "s", day, False, novelty, (), tuple(Fact(f"{cid}_{i}", t, True, "confirmado", ("syn:a",))
                                                                 for i, t in enumerate(facts)), ("syn:a",), synthetic=True)

    g = Golden([case("c1", "2026-12-01", "new", ["estreia em janeiro"]), case("c2", "2026-12-02", "repeat"),
                case("c3", "2026-12-03", "update", ["estreia dia 2"])], {"t": ["reality da BBC"]})
    assert g.timeline(g.cases[0]) == ["reality da BBC"]
    assert g.timeline(g.cases[2]) == ["reality da BBC", "estreia em janeiro"]  # vem do gabarito, não do agente
    assert not check(g)
    g.cases[2] = case("c3", "2026-12-03", "new", ["estreia dia 2"])
    assert check(g) == ["c3: new numa história já entregue (seria update)"]


def test_novelty_cases_cover_relevant_story_days_in_db():
    from tracker.golden.novelty import case_articles, load, story_members

    try:
        conn = psycopg.connect(DbSettings().conninfo("agent_ro"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    with conn:
        items = load_real(conn, ["divinity"])
    if not items:
        pytest.skip("banco sem coleta")
    g = load(EVALS.parent / "t2" / "novidade.toml", Path("/nao/existe"))
    members = story_members(EVALS / "clusters.toml")
    for c in g.cases:
        keys = {a.key for a in case_articles(c, items, members)}
        assert keys, c.id
        assert all(set(f.sources) <= keys for f in c.facts), c.id
    relevant = {s["id"] for b in tomllib.loads((EVALS / "clusters.toml").read_text(encoding="utf-8"))["block"]
                for s in b["story"] if s["relevant"]}
    days = {(s, items[k].published_at.astimezone(timezone.utc).date().isoformat())
            for s in relevant for k in members[s] if k in items}
    assert days == {(c.story, c.day) for c in g.cases}  # toda história relevante em todo dia tem caso


def test_volume_cases_are_deterministic_and_facts_fit_in_what_the_workflow_reads():
    from tracker.golden.volume_cases import CASES, build_articles, render
    from tracker.story_input import TEXT_CHARS

    assert render() == render()
    for case in CASES:
        articles, sources = build_articles(case)
        by_key = {f"syn:{a['id']}": a for a in articles}
        assert len(sources[case.headline.id]) == case.n_articles  # a manchete está em todas
        for f in case.extras:
            [key] = sources[f.id]  # cada fato secundário em uma matéria só
            art = by_key[key]
            assert getattr(f, art["language"]) in art["text"][:TEXT_CHARS]


def test_merge_per_article_dedupes_facts_and_picks_label():
    from tracker.golden.novelty_score import merge
    from tracker.schemas import NewFact, Novelty

    def fact(text, n):
        return NewFact(text=text, quote="x", source=n, status="confirmado")

    a = Novelty(label="update", new_facts=[fact("Demo jogável na PAX East em abril de 2027", "1")], reason="a")
    b = Novelty(label="new", new_facts=[fact("Demo jogável na PAX East em abril de 2027.", "2"),
                                        fact("Multiplayer para quatro jogadores confirmado", "2")], reason="b")
    c = Novelty(label="repeat", new_facts=[], reason="c")
    out = merge([a, b, c])
    assert out.label == "new"
    assert [f.source for f in out.new_facts] == ["1", "2"]
    assert merge([c]).label == "repeat"
    assert merge([a, c]).label == "update"
