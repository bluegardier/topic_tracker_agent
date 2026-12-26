import json
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tracker.sources import gdelt, google_news
from tracker.sources.items import SourceError

FIXTURES = Path(__file__).parent / "fixtures"


# --- Google News ---------------------------------------------------------------------------------------

def test_google_query_has_day_window_and_exclusions():
    q = google_news.build_query('"Reality Exemplo"', ["spoiler", "bolão online"], date(2026, 12, 11))
    assert q == '"Reality Exemplo" -spoiler -"bolão online" after:2026-12-11 before:2026-12-12'


def test_google_search_url_uses_edition():
    url = google_news.search_url('"GTA 6"', "pt")
    qs = parse_qs(urlsplit(url).query)
    assert qs["q"] == ['"GTA 6"'] and qs["hl"] == ["pt-BR"] and qs["ceid"] == ["BR:pt-419"]
    assert parse_qs(urlsplit(google_news.search_url("x", "en")).query)["gl"] == ["US"]
    assert parse_qs(urlsplit(google_news.search_url("x", "en-gb")).query)["ceid"] == ["GB:en"]
    assert parse_qs(urlsplit(google_news.search_url("x", "zh-tw")).query)["hl"] == ["zh-TW"]


def test_language_of_edition():
    assert [google_news.language_of(e) for e in ("pt", "en-gb", "zh-tw", "ja")] == ["pt", "en", "zh", "ja"]
    assert all(google_news.language_of(e) in gdelt.SOURCE_LANG for e in google_news.EDITIONS)


def test_parse_rss_items():
    items = google_news.parse_rss((FIXTURES / "google_news.xml").read_text(), "pt")
    assert len(items) == 2  # item sem link é descartado
    first = items[0]
    assert first.title == "Reality Exemplo anuncia data de estreia"  # sem " - Portal Um"
    assert first.source_name == "Portal Um"
    assert first.domain == "portalum.example"
    assert first.gn_id == "CBMiAAA111"
    assert first.item_key == "CBMiAAA111"
    assert first.published_at == datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)
    assert first.language == "pt"


def test_parse_rss_invalid():
    with pytest.raises(SourceError):
        google_news.parse_rss("<html>bloqueado</html>", "pt")
    with pytest.raises(SourceError):
        google_news.parse_rss("não é xml", "pt")


def test_clean_title_only_strips_matching_source():
    assert google_news.clean_title("A - B - Veículo", "Veículo") == "A - B"
    assert google_news.clean_title("A - B", "Outro") == "A - B"


def test_decoding_params_and_batchexecute_roundtrip():
    html = '<div data-n-a-id="X" data-n-a-ts="1798293946" data-n-a-sg="AbC-d"></div>'
    ts, sg = google_news.parse_decoding_params(html)
    assert (ts, sg) == ("1798293946", "AbC-d")
    body = google_news.batchexecute_body("CBMiAAA111", ts, sg)
    assert body.startswith("f.req=") and "CBMiAAA111" in body

    inner = json.dumps(["garturlres", "https://www.portalum.example/tv/materia", 1])
    response = ")]}'\n\n" + json.dumps([["wrb.fr", "Fbv4je", inner, None, None, None, "generic"], ["di", 10], ["af.httprm", 9, "x", 1]])
    assert google_news.parse_batchexecute(response) == "https://www.portalum.example/tv/materia"


def test_decoding_errors():
    with pytest.raises(SourceError):
        google_news.parse_decoding_params("<html>sem atributos</html>")
    with pytest.raises(SourceError):
        google_news.parse_batchexecute("formato errado")


# --- GDELT ---------------------------------------------------------------------------------------------

def test_gdelt_query_and_url():
    q = gdelt.build_query('"Reality Exemplo"', ["spoiler"], "pt")
    assert q == '"Reality Exemplo" -spoiler sourcelang:por'
    url = gdelt.search_url(q, datetime(2026, 12, 11, tzinfo=timezone.utc), datetime(2026, 12, 12, tzinfo=timezone.utc))
    qs = parse_qs(urlsplit(url).query)
    assert qs["startdatetime"] == ["20261211000000"] and qs["enddatetime"] == ["20261212000000"]
    assert qs["maxrecords"] == ["250"] and qs["format"] == ["json"]


def test_gdelt_parse():
    items = gdelt.parse_json((FIXTURES / "gdelt.json").read_text())
    assert len(items) == 2
    assert items[0].language == "pt"
    assert items[0].domain == "portalum.example"
    assert items[0].published_at == datetime(2026, 12, 11, 9, 15, tzinfo=timezone.utc)
    assert items[0].gn_id is None


def test_gdelt_empty_and_error():
    assert gdelt.parse_json("{}") == []
    with pytest.raises(SourceError):
        gdelt.parse_json("Please limit requests to one every 5 seconds")
