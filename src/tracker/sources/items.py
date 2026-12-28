"""Formato comum de um item de busca, independente da fonte."""

from dataclasses import dataclass
from datetime import datetime


class SourceError(Exception):
    """A fonte respondeu algo que não é um resultado válido (mensagem de erro, formato inesperado)."""


@dataclass(frozen=True)
class FeedItem:
    item_key: str
    url: str
    title: str
    source_name: str | None
    domain: str | None
    published_at: datetime | None
    language: str | None
    gn_id: str | None = None
    text: str | None = None  # texto completo, quando a fonte já traz (Steam)
