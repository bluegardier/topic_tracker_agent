"""Notícias da Steam (fonte oficial): avisos publicados pela própria produtora na página do jogo.

`api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=<appid>&count=100&maxlength=0
&feeds=steam_community_announcements&enddate=<unix>`. Pública, sem chave (docs: partner.steamgames.com/doc/webapi/ISteamNews).

- `feeds=steam_community_announcements` deixa só os avisos da produtora; sem ele vêm sites de terceiros.
- Devolve os `count` itens mais recentes antes de `enddate`; não há data de início. O Apex publica ~2 avisos por
  semana, então 100 itens cobrem ~1 ano.
- `contents` traz o texto inteiro em BBCode ([p], [b], [list], [img]...): limpo aqui, sem baixar página.
- Sem campo de idioma: os avisos do Apex são em inglês (assumido `en`).
"""

import html
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlencode

from tracker.sources.items import FeedItem, SourceError

BASE = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
OFFICIAL_FEED = "steam_community_announcements"
MAX_ITEMS = 100
LANGUAGE = "en"

_BLOCK = re.compile(r"\[/?(p|h\d|list|olist|\*|table|tr|td|th|hr|quote|code)\b[^\]]*\]|<br\s*/?>|</?p>", re.IGNORECASE)
_DROP = re.compile(r"\[(img|previewyoutube|video)\b[^\]]*\].*?\[/\1\]|\{STEAM_CLAN_IMAGE\}\S*", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"\[/?[a-z*]+(=[^\]]*)?[^\]]*\]|<[^>]+>", re.IGNORECASE)


def news_url(appid: str, end: datetime | None = None, count: int = MAX_ITEMS) -> str:
    params = {"appid": appid, "count": count, "maxlength": 0, "feeds": OFFICIAL_FEED, "format": "json"}
    if end is not None:
        params["enddate"] = int(end.timestamp())
    return f"{BASE}?{urlencode(params)}"


def clean_bbcode(text: str) -> str:
    """BBCode/HTML da Steam -> texto simples, um parágrafo por linha."""
    text = _DROP.sub(" ", text)
    text = _BLOCK.sub("\n", text)
    text = html.unescape(_TAG.sub("", text))
    lines = (re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def store_url(appid: str, gid: str) -> str:
    """Endereço estável do aviso na loja (o `url` da API aponta para um CDN)."""
    return f"https://store.steampowered.com/news/app/{appid}/view/{gid}"


def parse_json(text: str) -> list[FeedItem]:
    try:
        data = json.loads(text)["appnews"]
    except (ValueError, KeyError, TypeError) as exc:
        raise SourceError(f"Steam respondeu fora do formato: {text[:200]!r}") from exc
    items = []
    for n in data.get("newsitems", []):
        if n.get("feedname") != OFFICIAL_FEED or not n.get("gid"):
            continue
        appid = str(n.get("appid") or data.get("appid"))
        url = store_url(appid, str(n["gid"]))
        items.append(
            FeedItem(
                item_key=f"steam:{n['gid']}",
                url=url,
                title=(n.get("title") or "").strip(),
                source_name="Steam (oficial)",
                domain="store.steampowered.com",
                published_at=datetime.fromtimestamp(n["date"], timezone.utc) if n.get("date") else None,
                language=LANGUAGE,
                text=clean_bbcode(n.get("contents") or "") or None,
            )
        )
    return items
