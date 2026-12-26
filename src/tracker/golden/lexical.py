"""Similaridade lexical entre manchetes: camada 2 do dedup (baseline) e régua do sorteio de pares do golden set.

Mesma ideia do `story-v1` do market (Jaccard de n-gramas), adaptada a vários idiomas:
- texto normalizado (NFKC, minúsculas, só letras e números);
- n-gramas de **caracteres**: 3-gramas em escrita latina; 2-gramas quando há caracteres chineses/japoneses,
  porque essas línguas não separam palavras por espaço (e uma palavra costuma ter 2 caracteres).
Determinística e sem modelo. Não junta paráfrase nem idiomas diferentes: é o que o T1 precisa superar.
"""

import re
import unicodedata

CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return NON_WORD.sub(" ", text).replace("_", " ").strip()


def ngrams(text: str) -> frozenset[str]:
    norm = normalize(text)
    n = 2 if CJK.search(norm) else 3
    compact = norm.replace(" ", "") if n == 2 else f" {norm} "
    return frozenset(compact[i : i + n] for i in range(max(0, len(compact) - n + 1)))


def jaccard(a: frozenset, b: frozenset) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def title_similarity(a: str, b: str) -> float:
    return jaccard(ngrams(a), ngrams(b))
