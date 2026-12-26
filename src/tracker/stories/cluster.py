"""Agrupamento incremental por líder: cada artigo entra na história cujo líder (primeiro relato) é o mais parecido,
entre as histórias abertas na janela, se a similaridade passar do limiar; senão abre uma história nova.

Comparar só com o líder evita encadear A≈B≈C em histórias que não se parecem nas pontas (mesma escolha do
`story-v1` do market). A função de similaridade é injetada: lexical agora, embeddings no T1.
"""

from collections.abc import Callable, Sequence
from datetime import timedelta
from typing import TypeVar

T = TypeVar("T")


def leader_cluster(
    items: Sequence[T],
    similarity: Callable[[T, T], float],
    threshold: float,
    published_at: Callable[[T], object],
    key: Callable[[T], str],
    window: timedelta = timedelta(hours=72),
) -> dict[str, str]:
    """Devolve {chave do artigo: chave do líder da história}. Os itens são processados em ordem de publicação."""
    ordered = sorted(items, key=published_at)
    leaders: list[T] = []
    assignment: dict[str, str] = {}
    for it in ordered:
        best, best_sim = None, threshold
        for leader in leaders:
            if published_at(it) - published_at(leader) > window:
                continue
            s = similarity(it, leader)
            if s >= best_sim:
                best, best_sim = leader, s
        if best is None:
            leaders.append(it)
            assignment[key(it)] = key(it)
        else:
            assignment[key(it)] = key(best)
    return assignment
