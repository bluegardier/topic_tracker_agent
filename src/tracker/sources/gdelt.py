"""GDELT DOC 2.0 API: lista de artigos por termo, idioma e janela de tempo.

`api.gdeltproject.org/api/v2/doc/doc?query=<termo> sourcelang:por&mode=artlist&format=json&maxrecords=250
&startdatetime=AAAAMMDDHHMMSS&enddatetime=AAAAMMDDHHMMSS`.

Limites medidos (2026-12-26): no máximo uma requisição a cada 5 s; com tráfego de outros usuários na mesma rede
o 429 aparece mesmo respeitando isso, então o cliente faz backoff. Máximo 250 itens por busca; cobre ~3 meses.
O erro vem como texto puro com status 200 ou 429 (não JSON). Só metadados: sem texto do artigo.
`seendate` é quando o GDELT viu o artigo, não quando foi publicado.
"""

import json
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

from tracker.sources.items import FeedItem, SourceError
from tracker.urls import domain_of

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"
SOURCE_LANG = {"pt": "por", "en": "eng", "es": "spa", "fr": "fra", "de": "deu", "it": "ita", "nl": "nld",
               "ja": "jpn", "ko": "kor", "zh": "zho"}
LANGUAGE_NAMES = {"portuguese": "pt", "english": "en", "spanish": "es", "french": "fr", "german": "de",
                  "italian": "it", "dutch": "nl", "japanese": "ja", "korean": "ko", "chinese": "zh"}
MAX_ITEMS = 250


def build_query(term: str, exclude_terms: list[str], language: str) -> str:
    """`language` de 2 letras (a edição en-gb vira en antes de chegar aqui)."""
    excl = " ".join(f'-"{t}"' if " " in t else f"-{t}" for t in exclude_terms)
    return " ".join(p for p in (term, excl, f"sourcelang:{SOURCE_LANG[language]}") if p)


def _ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


def search_url(query: str, start: datetime, end: datetime) -> str:
    params = {
        "query": query,
        "mode": "artlist",
        "format": "json",
        "maxrecords": MAX_ITEMS,
        "sort": "datedesc",
        "startdatetime": _ts(start),
        "enddatetime": _ts(end),
    }
    return f"{BASE}?" + urlencode(params, quote_via=quote)


def parse_json(text: str) -> list[FeedItem]:
    """Itens da resposta. Resposta vazia vem como `{}`; mensagem de erro vem como texto puro."""
    try:
        data = json.loads(text, strict=False)
    except ValueError as exc:
        raise SourceError(f"GDELT respondeu texto: {text[:200]!r}") from exc
    items = []
    for a in data.get("articles", []):
        url = a.get("url")
        if not url:
            continue
        seen = a.get("seendate")
        items.append(
            FeedItem(
                item_key=url,
                url=url,
                title=(a.get("title") or "").strip(),
                source_name=a.get("domain"),
                domain=domain_of(url),
                published_at=datetime.strptime(seen, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc) if seen else None,
                language=LANGUAGE_NAMES.get((a.get("language") or "").lower(), "other"),
            )
        )
    return items
