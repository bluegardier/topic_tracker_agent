"""URL canônica: camada 1 do dedup (docs/dedup/camadas.md).

O mesmo artigo chega com variações de URL (utm_* de rede social, http × https, www, versão AMP, fragmento).
Todas viram uma chave só, `canonical_url`, que é única em core.article.
"""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Parâmetros de rastreamento: não mudam o conteúdo da página.
TRACKING_PARAMS = frozenset({
    "fbclid", "gclid", "dclid", "msclkid", "igshid", "mc_cid", "mc_eid", "ocid", "cmpid", "ref", "ref_src",
    "ref_url", "spm", "_ga", "_gl", "amp", "outputtype", "ito", "s_cid", "xtor", "guccounter",
})
TRACKING_PREFIXES = ("utm_", "at_", "pk_", "hsa_")


def _is_tracking(key: str) -> bool:
    k = key.lower()
    return k in TRACKING_PARAMS or k.startswith(TRACKING_PREFIXES)


def domain_of(url: str) -> str:
    """Host em minúsculas e sem `www.` (ex.: `g1.globo.com`)."""
    host = (urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


def canonicalize_url(url: str) -> str:
    """Normaliza a URL para comparar artigos.

    - esquema vira https, host em minúsculas, sem `www.` e sem porta padrão;
    - remove fragmento, parâmetros de rastreamento e o sufixo `/amp`;
    - ordena os parâmetros restantes; remove a barra final (menos na raiz).
    """
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"URL sem esquema http(s) ou sem host: {url!r}")

    host = domain_of(url)
    if parts.port and parts.port not in (80, 443):
        host = f"{host}:{parts.port}"

    path = parts.path or "/"
    for suffix in ("/amp/", "/amp", ".amp"):
        if path.endswith(suffix) and len(path) > len(suffix):
            path = path[: -len(suffix)]
            break
    if len(path) > 1:
        path = path.rstrip("/") or "/"

    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking(k))
    return urlunsplit(("https", host, path, urlencode(query), ""))
