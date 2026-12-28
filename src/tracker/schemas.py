import operator

from langchain_core.messages import HumanMessage, SystemMessage, AnyMessage
from langgraph.graph.message import add_messages
from typing import Annotated, TypedDict, Literal
from unittest.mock import Base
from pydantic import BaseModel

class TopicSpec(BaseModel):
    slug: str; name: str
    entities: list[str]      # ["Divinity", "Larian Studios", "Swen Vincke"]
    exclusions: list[str]    # ["Divinity: Original Sin 2", "Baldur's Gate 3 sozinho"]
    interests: list[str]     # ["data de lançamento", "gameplay", "plataformas"]

class Triage(BaseModel):
    relevant: bool
    category: Category | None
    reason: str

class StoryState(TypedDict):           # uma execução por história
    topic_spec: TopicSpec
    story: dict
    triage: Triage | None
    novelty: Novelty | None
    draft: StoryUpdate | None
    grounding_errors: list[str]
    critique: Critique | None
    rounds: int

class DayState(TypedDict):             # o dia inteiro
    topic_spec: TopicSpec
    day: date
    stories: list[dict]
    updates: Annotated[list[StoryUpdate], operator.add]   # cada ramo acrescenta, nenhum sobrescreve
    hidden: Annotated[list[str], operator.add]