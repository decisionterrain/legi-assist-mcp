"""Public tool results. File formats are confined to data.py."""

from collections.abc import Sequence
from typing import Generic, Literal, Self, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    next_offset: int | None

    @classmethod
    def of(cls, items: Sequence[T], offset: int, limit: int) -> Self:
        end = offset + limit
        return cls(items=items[offset:end], total=len(items), next_offset=end if end < len(items) else None)


class Agency(BaseModel):
    name: str
    url: str | None
    acronym: str | None
    aliases: str | None
    ai_summary: str | None


class Relevance(BaseModel):
    agency: str
    rating: int | None
    explanation: str | None


class Analysis(BaseModel):
    summary: str | None
    fiscal_impact: str | None
    funding: float | None
    start_year: int | None
    end_year: int | None
    stakeholders: str | None
    responsible_party: str | None
    agency_relevance: list[Relevance]


class BillHeader(BaseModel):
    session: int
    bill_number: str
    title: str
    status: str | None
    primary_sponsor: str | None
    official_url: str
    first_seen: str | None
    last_updated: str | None


class Bill(BillHeader):
    synopsis: str | None
    sponsors: list[str]
    subjects: list[str]
    chapter: str | None
    crossfile: str | None
    crossfile_url: str | None
    status_as_of: str | None
    ai_analysis: Analysis | None


class BillDetails(Bill):
    available_documents: list[str]


class TextPage(BaseModel):
    session: int
    bill_number: str
    document: str
    provenance: Literal["pdf_extraction", "ai_reconstruction"]
    official_url: str
    text: str
    offset: int
    total_characters: int
    next_offset: int | None
