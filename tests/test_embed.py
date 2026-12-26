"""Embeddings com embedder falso (sem chamar o Gemini)."""

import hashlib
from datetime import datetime, timezone

import pytest

from tracker.embed import DIM, call_with_retry, cosine, input_hash, normalize, synthetic_vectors
from tracker.golden.items import Item
from tracker.golden.score import lexical, variants


def fake_embedder(texts):
    """Vetor determinístico por texto: mesmo texto, mesmo vetor."""
    out = []
    for t in texts:
        h = hashlib.sha256(t.encode()).digest()
        out.append([h[i % len(h)] - 127.5 for i in range(DIM)])
    return out


def test_normalize_and_cosine():
    v = normalize([3.0, 4.0])
    assert v == [0.6, 0.8]
    assert cosine(v, v) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        normalize([0.0, 0.0])


def test_retry_then_success():
    calls = {"n": 0}
    waits = []

    def flaky(texts):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("429")
        return [[1.0, 0.0] for _ in texts]

    assert call_with_retry(flaky, ["a"], None, backoff=1, sleep=waits.append) == [[1.0, 0.0]]
    assert waits == [1, 2]


def test_hash_changes_with_text_and_model():
    assert input_hash("m", "title", "a") != input_hash("m", "title", "b")
    assert input_hash("m", "title", "a") != input_hash("n", "title", "a")


def test_synthetic_cache(tmp_path):
    items = [Item("syn:a", "x", "Larian confirma Divinity", "pt", datetime(2027, 1, 1, tzinfo=timezone.utc))]
    cache = tmp_path / "cache.json"
    first = synthetic_vectors(items, fake_embedder, cache_path=cache)
    assert len(first["syn:a"]) == DIM
    # segunda vez sai do cache: sem embedder não falha
    assert synthetic_vectors(items, None, cache_path=cache) == first


def test_hybrid_variants_mix_both():
    a = Item("a", "x", "Larian confirma Divinity", "pt", datetime(2027, 1, 1, tzinfo=timezone.utc))
    b = Item("b", "x", "Larian confirma Divinity para PS5", "pt", datetime(2027, 1, 1, tzinfo=timezone.utc))
    vectors = {"a": normalize([1.0, 0.0]), "b": normalize([0.0, 1.0])}  # semântica 0
    hyb = variants("hybrid", vectors)
    assert hyb["hybrid w=0.5"](a, b) == pytest.approx(0.5 * lexical(a, b))
    assert variants("semantic", vectors)["semantic"](a, a) == pytest.approx(1.0)
