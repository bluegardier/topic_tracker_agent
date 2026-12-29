"""Formatos de entrada e saída da API (validados pelo FastAPI; viram o OpenAPI em /api/v1/openapi.json)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from tracker.feedback import FeedbackKind
from tracker.schemas import Category


class Query(BaseModel):
    edition: str
    term: str


class TopicOut(BaseModel):
    slug: str
    name: str
    active: bool
    entities: list[str]
    exclusions: list[str]
    interests: list[str]
    spec_approved: bool
    queries: list[Query]
    deliveries: int
    last_delivery_day: date | None


class TopicPatch(BaseModel):
    active: bool


class DeleteOut(BaseModel):
    slug: str
    deleted: dict[str, int]


class ConversationStart(BaseModel):
    request: str = Field(min_length=3, max_length=2000, description="O pedido livre, ex.: 'quero acompanhar o Silksong'.")


class ConversationReply(BaseModel):
    text: str = Field(min_length=1, max_length=2000, description="Resposta à pergunta, 's', 'n' ou uma correção.")


ConversationStatus = Literal["question", "confirm", "saved", "cancelled", "gave_up"]


class ConversationOut(BaseModel):
    conversation_id: str
    status: ConversationStatus
    text: str
    spec: dict | None = None
    turns: int
    max_turns: int
    topic: str | None = None
    job_id: int | None = None


class JobOut(BaseModel):
    job_id: int
    kind: str
    topic_id: int | None
    params: dict
    status: Literal["queued", "running", "done", "failed", "dead"]
    step: str | None
    progress: dict
    error: str | None
    attempts: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    not_before: datetime | None = None


class FactOut(BaseModel):
    text: str
    quote: str
    status: str
    article_id: int | None


class SourceOut(BaseModel):
    article_id: int
    source: str | None
    title: str
    url: str
    language: str | None


class FeedbackGiven(BaseModel):
    kind: str
    category_suggested: str | None
    note: str | None
    created_at: datetime


class DeliveryOut(BaseModel):
    delivery_id: int
    topic: str
    topic_name: str
    day: date
    story_id: int | None
    headline: str
    summary: str
    category: str
    novelty: str
    importance: str
    confidence: float
    verified: bool
    created_at: datetime
    facts: list[FactOut]
    sources: list[SourceOut]
    feedback: list[FeedbackGiven]


class DayRunOut(BaseModel):
    stories: int
    delivered: int
    hidden: dict[str, int]
    errors: list[str]
    warnings: list[str]


class DigestBlock(BaseModel):
    topic: str
    topic_name: str
    run: DayRunOut | None
    deliveries: list[DeliveryOut]


class FeedbackIn(BaseModel):
    delivery_id: int
    kind: FeedbackKind
    category_suggested: Category | None = None
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def category_only_when_wrong(self):
        if (self.kind == "categoria_errada") != (self.category_suggested is not None):
            raise ValueError("categoria_errada pede category_suggested; os outros tipos não")
        return self


class FeedbackOut(BaseModel):
    feedback_id: int
    delivery_id: int
    kind: str
    category_suggested: str | None
    note: str | None
    created_at: datetime
