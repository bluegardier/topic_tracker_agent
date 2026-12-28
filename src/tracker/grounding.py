"""Conferência de fontes (T2, passo 5): todo fato novo precisa de um trecho que exista no artigo que ele cita.

É código, sem LLM: o sinal mais confiável que o crítico tem, porque não depende da opinião de ninguém.

Exemplo:
    fato: "Gameplay em 22/4/2027 na PAX East", quote "will occur on April 22, 2027", source "3"
    -> procura o trecho no texto (e na manchete) do artigo n=3, como o LLM o viu (texto cortado).
    Achou: sem erro. Não achou: "fato 1: trecho não está no artigo 3".

Tolerâncias (o que NÃO conta como erro): maiúsculas e minúsculas, aspas curvas × retas, aspas duplas puladas, espaços repetidos e
reticências no meio do trecho ("A ... B" vale se A e B aparecem nessa ordem).
"""

import re
import unicodedata

from tracker.schemas import NewFact

_QUOTES = str.maketrans({"’": "'", "‘": "'", "´": "'", "`": "'", "“": '"', "”": '"', "«": '"', "»": '"',
                         "–": "-", "—": "-", "\u00a0": " "})
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…|\[\.\.\.\])\s*")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _comparable(text: str) -> str:
    """Para comparar trecho e texto: sem aspas duplas. Ao copiar uma citação dentro de outra, o LLM costuma pular
    uma aspa (caso real: `renders" and will` copiado como `renders and will`), e isso não muda o que o trecho prova."""
    return re.sub(r"\s+", " ", normalize(text).replace('"', " ")).strip()


def resolve_source(source: str, articles: list[dict]) -> dict | None:
    """Aceita o número do artigo ("3", "n=3", "artigo 3") ou a chave (gn:...). Devolve o artigo ou None."""
    s = source.strip()
    by_key = {a["key"]: a for a in articles if a.get("key")}
    if s in by_key:
        return by_key[s]
    m = re.search(r"\d+", s)
    if m:
        n = int(m.group())
        return next((a for a in articles if a.get("n") == n), None)
    return None


def quote_in(quote: str, haystack: str) -> bool:
    """O trecho está no texto? Partes separadas por reticências precisam aparecer em ordem."""
    hay = _comparable(haystack)
    pos = 0
    parts = [p.strip(" \"'.,;:") for p in _ELLIPSIS.split(_comparable(quote))]
    parts = [p for p in parts if p]
    if not parts:
        return False
    for part in parts:
        i = hay.find(part, pos)
        if i < 0:
            return False
        pos = i + len(part)
    return True


def check_facts(facts: list[NewFact], articles: list[dict]) -> list[str]:
    """Um erro por fato sem prova. Lista vazia = todos os fatos têm trecho no artigo citado."""
    errors = []
    for i, f in enumerate(facts, start=1):
        art = resolve_source(f.source, articles)
        if art is None:
            errors.append(f"fato {i}: cita o artigo {f.source!r}, que não existe nesta história")
            continue
        n = art.get("n", f.source)
        if len(normalize(f.quote)) < 12:
            errors.append(f"fato {i}: trecho curto demais para provar alguma coisa ({f.quote!r})")
        elif not quote_in(f.quote, f"{art.get('title') or ''}\n{art.get('text') or ''}"):
            where = "no artigo" if art.get("text") else "na manchete (o artigo não tem texto)"
            errors.append(f"fato {i}: trecho não está {where} {n}: {f.quote[:80]!r}")
    return errors


def fact_confidence(facts: list[NewFact], articles: list[dict], grounding_errors: list[str] | None = None) -> float:
    """Confiança da notícia, calculada (não pedida ao LLM): média por fato, menos uma penalidade por fato sem prova.

    Por fato: confirmado vindo de fonte oficial 1,0; confirmado 0,8; rumor 0,4.
    Ex.: PAX East (3 fatos confirmados, um da Steam oficial) -> (1,0 + 0,8 + 0,8) / 3 = 0,87.
    Rumor do companheiro (1 fato rumor) -> 0,4. Cada erro da conferência de fontes tira 0,2.
    """
    if not facts:
        return 0.0
    scores = []
    for f in facts:
        art = resolve_source(f.source, articles) or {}
        scores.append(0.4 if f.status == "rumor" else 1.0 if art.get("official") else 0.8)
    value = sum(scores) / len(scores) - 0.2 * len(grounding_errors or [])
    return round(max(0.0, min(1.0, value)), 2)
