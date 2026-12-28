"""Regras do resumo conferidas em código (T2): usadas pelo crítico do grafo e pelo verificador do golden.

Uma lista vazia de problemas = o texto passou em todas as regras. Ver `docs/agente/resumo.md`.
"""

import re

from tracker.grounding import normalize

HEADLINE_MAX = 110
SUMMARY_MAX = 450
HEDGES = re.compile(r"\b(rumor\w*|boato\w*|pode|podem|poderia|possível|possivelmente|suposto|supostamente|segundo|"
                    r"insider|vazamento|vazad\w*|especula\w*|fãs|teoria|indício\w*|dataminer\w*|sem confirma\w*|"
                    r"não (foi |foram |está |é )?confirmad\w*|ainda não)\b", re.I)
OPINION = re.compile(r"!|\b(incrível|incríveis|ótim\w*|imperdível|promissor\w*|empolgante|decepcionante|"
                     r"fantástic\w*|espetacular)\b", re.I)
PT = re.compile(r"\b(de|que|o|a|os|as|e|do|da|em|um|uma|para|com|não)\b", re.I)
# Palavras comuns que, sem acento, denunciam texto sem acentuação ("sera", "tera", "nao").
NO_ACCENT = re.compile(r"\b(sera|serao|tera|terao|nao|serie|series|estreara|lancara|retornara|tambem|ja|apos|ate|so|voce)\b", re.I)
EN = re.compile(r"\b(the|and|of|to|is|in|will|with|for|that)\b", re.I)


def numbers(text: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+", text)}


def sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s])


def check(summary: dict, facts: list[dict]) -> list[str]:
    """Problemas de um resumo. Lista vazia = passou em todas as regras."""
    text = f"{summary['headline']}\n{summary['summary']}"
    problems = []
    allowed = numbers(" ".join(f"{f['text']} {f['quote']}" for f in facts))
    extra = numbers(text) - allowed
    if extra:
        problems.append(f"número que não está nos fatos: {', '.join(sorted(extra))}")
    rumors = [f for f in facts if f["status"] == "rumor"]
    if rumors and not HEDGES.search(summary["summary"]):
        problems.append("tem fato rumor, mas o resumo não sinaliza")
    if rumors and len(rumors) == len(facts) and not HEDGES.search(summary["headline"]):
        problems.append("só há rumores, mas a manchete não sinaliza")
    if len(summary["headline"]) > HEADLINE_MAX:
        problems.append(f"manchete com {len(summary['headline'])} caracteres (máx. {HEADLINE_MAX})")
    if sentences(summary["summary"]) > 3 or len(summary["summary"]) > SUMMARY_MAX:
        problems.append(f"resumo longo: {sentences(summary['summary'])} frases, {len(summary['summary'])} caracteres")
    if len(EN.findall(normalize(text))) > len(PT.findall(normalize(text))):
        problems.append("parece estar em inglês")
    if NO_ACCENT.search(text):
        problems.append(f"sem acento: {NO_ACCENT.search(text).group()!r}")
    if OPINION.search(text):
        problems.append(f"opinião ou exclamação: {OPINION.search(text).group()!r}")
    return problems
