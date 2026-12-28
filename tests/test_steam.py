from datetime import datetime, timezone

from tracker.sources.steam import clean_bbcode, news_url, parse_json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_keeps_only_official_feed_and_cleans_text():
    items = parse_json((FIXTURES / "steam.json").read_text())
    assert [i.item_key for i in items] == ["steam:900001"]  # site de terceiros fica de fora
    it = items[0]
    assert it.url == "https://store.steampowered.com/news/app/1172470/view/900001"
    assert it.language == "en" and it.source_name == "Steam (oficial)"
    assert it.published_at == datetime.fromtimestamp(1797036930, timezone.utc)
    assert it.text == "FIXED:\nAn issue on the train in Winter Express\nADJUSTED:\nCrypto’s EMP reduced full shield damage to 50"


def test_clean_bbcode_links_and_images():
    assert clean_bbcode("[p]Veja [url=https://x.y]as notas[/url][/p][previewyoutube=abc][/previewyoutube]") == "Veja as notas"


def test_news_url_filters_official_feed():
    url = news_url("1172470", datetime(2026, 12, 28, tzinfo=timezone.utc))
    assert "feeds=steam_community_announcements" in url and "maxlength=0" in url and "enddate=1798416000" in url
