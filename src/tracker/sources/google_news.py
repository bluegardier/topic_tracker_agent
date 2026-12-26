"""Google News RSS: busca por termo, parse do feed e resolução do link do Google para a URL do veículo.

Busca: `news.google.com/rss/search?q=<termo> after:AAAA-MM-DD before:AAAA-MM-DD&hl=..&gl=..&ceid=..`.
Limites medidos (2026-12-26): no máximo 100 itens por busca; a janela por dia é aproximada (uma janela de um dia
traz itens do dia anterior também). Janela cheia (100 itens) = resultado cortado: o relatório mostra quantas.

Resolução do link: o feed só traz `news.google.com/rss/articles/<id>`. Desde 2024 o id não decodifica sozinho:
é preciso baixar a página do artigo no Google (atributos `data-n-a-ts` e `data-n-a-sg`) e enviar ao endpoint
interno `batchexecute`. Não é API pública: pode quebrar sem aviso. Por isso o resultado fica em raw.gnews_link.
"""

import json
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlencode, urlsplit

from tracker.sources.items import FeedItem, SourceError
from tracker.urls import domain_of

BASE = "https://news.google.com"
# Edição = idioma de 2 letras + região opcional. Chinês: a edição da China quase não traz resultado (medido em
# 2026-12-26: 2 itens × 12 na de Taiwan), então zh-tw (tradicional) é a edição chinesa.
EDITIONS = {
    "pt": {"hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"},
    "en": {"hl": "en-US", "gl": "US", "ceid": "US:en"},
    "en-gb": {"hl": "en-GB", "gl": "GB", "ceid": "GB:en"},
    "es": {"hl": "es-419", "gl": "MX", "ceid": "MX:es-419"},
    "fr": {"hl": "fr", "gl": "FR", "ceid": "FR:fr"},
    "de": {"hl": "de", "gl": "DE", "ceid": "DE:de"},
    "it": {"hl": "it", "gl": "IT", "ceid": "IT:it"},
    "nl": {"hl": "nl", "gl": "NL", "ceid": "NL:nl"},
    "ja": {"hl": "ja", "gl": "JP", "ceid": "JP:ja"},
    "ko": {"hl": "ko", "gl": "KR", "ceid": "KR:ko"},
    "zh-tw": {"hl": "zh-TW", "gl": "TW", "ceid": "TW:zh-Hant"},
}


def language_of(edition: str) -> str:
    """Idioma de 2 letras da edição (en-gb -> en, zh-tw -> zh)."""
    return edition.split("-")[0]
MAX_ITEMS = 100
BATCHEXECUTE_URL = f"{BASE}/_/DotsSplashUi/data/batchexecute"


def _exclusions(exclude_terms: list[str]) -> str:
    return " ".join(f'-"{t}"' if " " in t else f"-{t}" for t in exclude_terms)


def build_query(term: str, exclude_terms: list[str], day: date) -> str:
    """Termo + exclusões + janela de um dia (`after:` dia, `before:` dia seguinte)."""
    parts = [term, _exclusions(exclude_terms), f"after:{day.isoformat()}", f"before:{(day + timedelta(days=1)).isoformat()}"]
    return " ".join(p for p in parts if p)


def search_url(query: str, edition: str) -> str:
    return f"{BASE}/rss/search?" + urlencode({"q": query, **EDITIONS[edition]}, quote_via=quote)


def gn_id_from_link(link: str) -> str | None:
    m = re.search(r"/articles/([^/?#]+)", urlsplit(link).path)
    return m.group(1) if m else None


def clean_title(title: str, source_name: str | None) -> str:
    """Remove o sufixo ` - Veículo` que o Google News acrescenta à manchete."""
    title = title.strip()
    if source_name and title.endswith(f" - {source_name}"):
        return title[: -len(source_name) - 3].strip()
    return title


def parse_rss(xml_text: str, language: str) -> list[FeedItem]:
    """Itens do feed. O `description` do Google repete a manchete com HTML: é descartado."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SourceError(f"RSS inválido: {exc}") from exc
    channel = root.find("channel")
    if channel is None:
        raise SourceError("RSS sem <channel>")

    items = []
    for el in channel.findall("item"):
        link = (el.findtext("link") or "").strip()
        title = el.findtext("title") or ""
        if not link or not title:
            continue
        source_el = el.find("source")
        source_name = source_el.text.strip() if source_el is not None and source_el.text else None
        source_url = source_el.get("url") if source_el is not None else None
        pub = el.findtext("pubDate")
        items.append(
            FeedItem(
                item_key=(el.findtext("guid") or link).strip(),
                url=link,
                title=clean_title(title, source_name),
                source_name=source_name,
                domain=domain_of(source_url) if source_url else None,
                published_at=parsedate_to_datetime(pub) if pub else None,
                language=language,
                gn_id=gn_id_from_link(link),
            )
        )
    return items


# --- resolução do link -------------------------------------------------------------------------------

def article_page_url(gn_id: str) -> str:
    return f"{BASE}/rss/articles/{gn_id}"


def parse_decoding_params(html: str) -> tuple[str, str]:
    """(timestamp, assinatura) que a página do Google traz para decodificar o id."""
    ts = re.search(r'data-n-a-ts="([^"]+)"', html)
    sg = re.search(r'data-n-a-sg="([^"]+)"', html)
    if not ts or not sg:
        raise SourceError("página do Google News sem data-n-a-ts/data-n-a-sg")
    return ts.group(1), sg.group(1)


def batchexecute_body(gn_id: str, ts: str, sg: str) -> str:
    inner = (
        '["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],'
        f'"X","X",1,[1,1,1],1,1,null,0,0,null,0],"{gn_id}",{ts},"{sg}"]'
    )
    return "f.req=" + quote(json.dumps([[["Fbv4je", inner]]]))


def parse_batchexecute(text: str) -> str:
    """URL do veículo na resposta do batchexecute."""
    try:
        parsed = json.loads(text.split("\n\n")[1])[:-2]
        url = json.loads(parsed[0][2])[1]
    except (IndexError, ValueError, TypeError) as exc:
        raise SourceError(f"resposta do batchexecute em formato inesperado: {exc}") from exc
    if not isinstance(url, str) or not url.startswith("http"):
        raise SourceError(f"batchexecute não devolveu URL: {url!r}")
    return url
