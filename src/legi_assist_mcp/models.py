"""Public tool results. File formats are confined to data.py."""

from collections.abc import Sequence
from typing import Generic, Literal, Self, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    next_offset: int | None

    @classmethod
    def of(cls, items: Sequence[T], offset: int, limit: int) -> Self:
        end = offset + limit
        return cls(items=items[offset:end], total=len(items), next_offset=end if end < len(items) else None)


class SessionCoverage(BaseModel):
    session: int
    indexed_bills: int | None
    bill_texts: int | None
    text_only_bills: int | None
    fiscal_notes: int | None
    amendments: int | None
    amended_texts: int | None
    latest_first_seen: str | None
    latest_last_updated: str | None
    latest_status_as_of: str | None
    index_error: str | None


class SessionPage(Page[int]):
    coverage: list[SessionCoverage]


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
    record_type: Literal["indexed", "text_only", "crossfile_only"]
    official_url: str
    crossfile: str | None
    crossfile_url: str | None
    title: str | None = None
    status: str | None = None
    primary_sponsor: str | None = None
    first_seen: str | None = None
    last_updated: str | None = None


class Committee(BaseModel):
    chamber: Literal["House", "Senate"]
    role: Literal["primary", "secondary"]
    name: str | None
    hearing_datetime: str | None


class Bill(BillHeader):
    committees: list[Committee] = Field(default_factory=list)
    synopsis: str | None = None
    sponsors: list[str] = Field(default_factory=list)
    subjects: list[str] = Field(default_factory=list)
    chapter: str | None = None
    status_as_of: str | None = None
    ai_analysis: Analysis | None = None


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
