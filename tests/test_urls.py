import pytest

from tracker.urls import canonicalize_url, domain_of


@pytest.mark.parametrize(
    "a, b",
    [
        ("https://www.g1.example/tv/noticia.ghtml", "http://g1.example/tv/noticia.ghtml"),
        ("https://g1.example/tv/noticia.ghtml?utm_source=twitter&utm_medium=social", "https://g1.example/tv/noticia.ghtml"),
        ("https://g1.example/tv/noticia/", "https://g1.example/tv/noticia"),
        ("https://g1.example/tv/noticia#comentarios", "https://g1.example/tv/noticia"),
        ("https://G1.Example:443/tv/noticia", "https://g1.example/tv/noticia"),
        ("https://site.example/a/noticia/amp/", "https://site.example/a/noticia"),
        ("https://site.example/a/noticia?fbclid=abc&id=7", "https://site.example/a/noticia?id=7"),
        ("https://site.example/a?b=2&a=1", "https://site.example/a?a=1&b=2"),
    ],
)
def test_variants_share_canonical_url(a, b):
    assert canonicalize_url(a) == canonicalize_url(b)


def test_content_params_are_kept():
    assert canonicalize_url("https://site.example/materia?id=1") != canonicalize_url("https://site.example/materia?id=2")


def test_root_keeps_slash():
    assert canonicalize_url("https://site.example") == "https://site.example/"


def test_amp_alone_is_not_stripped():
    assert canonicalize_url("https://site.example/amp") == "https://site.example/amp"


@pytest.mark.parametrize("bad", ["ftp://site.example/x", "/relativo", "nada"])
def test_rejects_non_http(bad):
    with pytest.raises(ValueError):
        canonicalize_url(bad)


def test_domain_of_strips_www():
    assert domain_of("https://www.BBC.com/portuguese") == "bbc.com"
