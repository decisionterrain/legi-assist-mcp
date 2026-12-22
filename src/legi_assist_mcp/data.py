"""Translate Legi-Assist's generated exports and Markdown names to tool results."""

import re
from datetime import datetime
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from .files import Files
from .models import Agency, Analysis, Bill, BillDetails, Relevance, TextPage

SESSION = re.compile(r"([1-9][0-9]{3})rs")
BILL = re.compile(r"[HS][BJ][0-9]{4}")
INDEX = "frontend_data.json"
DOCUMENTS = {"bill": ".md", "fiscal_note": "_fn.md", "amended": "_amended.md"}
AMENDMENT = re.compile(r"_amd([0-9]{6}_[0-9]{1,2})\.md")


def _string(value: Any, limit: int = 2048) -> str | None:
    if isinstance(value, str) and len(value) <= limit:
        return value.strip().encode("utf-8", "replace").decode() or None
    return None


def _objects(value: Any) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _names(value: Any) -> list[str]:
    return [name for item in _objects(value) if (name := _string(item.get("Name"), 160))]


def _timestamp(value: Any) -> str | None:
    if isinstance(value, str) and len(value) <= 32:
        try:
            timestamp = datetime.fromisoformat(value)
            if timestamp.tzinfo is None:
                return timestamp.isoformat()
        except ValueError:
            pass
    return None


def _official_url(year: int, number: str) -> str:
    return f"https://mgaleg.maryland.gov/mgawebsite/Legislation/Details/{number}?ys={year}RS"


def _agencies(raw: Any) -> list[Agency]:
    if not isinstance(raw, dict):
        raise ToolError("Expected a JSON object of agency profiles.")
    profiles = []
    for item in raw.values():
        if not isinstance(item, dict) or not (name := _string(item.get("Agency Name"), 160)):
            continue
        url = _string(item.get("URL"), 512)
        profiles.append(
            Agency(
                name=name,
                url=url if url and url.startswith("https://") else None,
                acronym=_string(item.get("Acronym"), 64),
                aliases=_string(item.get("Alias"), 512),
                ai_summary=_string(item.get("Summary")),
            )
        )
    return sorted(profiles, key=lambda a: a.name.casefold())


def _year(value: Any) -> int | None:
    return value if type(value) is int and 1000 <= value <= 9999 else None


def _analysis(row: dict) -> Analysis | None:
    agencies = []
    for item in _objects(row.get("agency_relevance")):
        name = _string(item.get("agency_name"), 160)
        if not name or item.get("is_relevant", True) is not True:
            continue
        rating = item.get("relevance_rating")
        agencies.append(
            Relevance(
                agency=name,
                rating=rating if type(rating) is int and 1 <= rating <= 5 else None,
                explanation=_string(item.get("relevance_explanation"), 1024),
            )
        )
    funding = row.get("funding")
    if type(funding) not in (int, float) or not -1e308 <= funding <= 1e308:
        funding = None
    analysis = Analysis(
        summary=_string(row.get("bill_summary")),
        fiscal_impact=_string(row.get("fiscal_impact_summary")),
        funding=funding,
        start_year=_year(row.get("start_year")),
        end_year=_year(row.get("end_year")),
        responsible_party=_string(row.get("responsible_party")),
        stakeholders=_string(row.get("stakeholders")),
        agency_relevance=agencies,
    )
    return analysis if any(v is not None and v != [] for _, v in analysis) else None


def _bills(raw: Any, year: int) -> dict[str, Bill]:
    if not isinstance(raw, list):
        raise ToolError("Expected a JSON array of bill records.")
    bills = {}
    for row in _objects(raw):
        number = _string(row.get("BillNumber"), 6)
        title = _string(row.get("Title"), 512)
        if not number or not BILL.fullmatch(number) or not title:
            continue
        crossfile = _string(row.get("CrossfileBillNumber"), 6)
        if crossfile and not BILL.fullmatch(crossfile):
            crossfile = None
        bills[number] = Bill(
            session=year,
            bill_number=number,
            title=title,
            status=_string(row.get("Status"), 512),
            primary_sponsor=_string(row.get("SponsorPrimary"), 160),
            official_url=_official_url(year, number),
            first_seen=_timestamp(row.get("first_seen")),
            last_updated=_timestamp(row.get("last_updated")),
            synopsis=_string(row.get("Synopsis")),
            sponsors=_names(row.get("Sponsors")),
            subjects=_names(row.get("BroadSubjects")) + _names(row.get("NarrowSubjects")),
            chapter=_string(row.get("ChapterNumber"), 32),
            crossfile=crossfile,
            crossfile_url=_official_url(year, crossfile) if crossfile else None,
            status_as_of=_timestamp(row.get("StatusCurrentAsOf")),
            ai_analysis=_analysis(row),
        )
    return dict(sorted(bills.items()))


def _number(bill_number: str) -> str:
    number = bill_number.upper().replace(" ", "")
    normalized = number[:2] + number[2:].zfill(4)
    if not BILL.fullmatch(normalized):
        raise ToolError("Invalid bill number.")
    return normalized


class Data:
    def __init__(self, files: Files):
        self.files = files

    def sessions(self) -> list[int]:
        years = [
            int(match[1])
            for name in self.files.names()
            if (match := SESSION.fullmatch(name)) and self.files.exists(name, INDEX)
        ]
        return sorted(years, reverse=True)

    def agencies(self) -> list[Agency]:
        return self.files.export("maryland_agencies.json", parse=_agencies)

    def bills(self, year: int) -> dict[str, Bill]:
        return self.files.export(f"{year}rs", INDEX, parse=lambda raw: _bills(raw, year))

    def details(self, year: int, bill_number: str) -> BillDetails:
        number = _number(bill_number)
        bill = self.bills(year).get(number)
        if bill is None:
            raise ToolError("Bill not found in this session's export.")
        directory = (f"{year}rs", "md")
        try:
            names = self.files.names(*directory)
        except ToolError:
            names = []
        documents = dict(DOCUMENTS)
        for name in sorted(names):
            if name.startswith(number) and (match := AMENDMENT.fullmatch(name[len(number) :])):
                documents[f"amendment:{match[1]}"] = match[0]
        available = [
            key for key, suffix in documents.items() if self.files.exists(*directory, number + suffix)
        ]
        if len(available) > 100 or len(bill.model_dump_json()) > 65536:
            raise ToolError("Bill details exceed the response limit.")
        return BillDetails(**bill.model_dump(), available_documents=available)

    def text(self, year: int, bill_number: str, document: str, offset: int, limit: int) -> TextPage:
        number = _number(bill_number)
        suffix = DOCUMENTS.get(document)
        if suffix is None:
            suffix = f"_amd{document.removeprefix('amendment:')}.md"
            if not AMENDMENT.fullmatch(suffix):
                raise ToolError("Invalid document identifier.")
        text = self.files.text(f"{year}rs", "md", number + suffix)
        end = offset + limit
        return TextPage(
            session=year,
            bill_number=number,
            document=document,
            provenance="ai_reconstruction" if document == "amended" else "pdf_extraction",
            official_url=_official_url(year, number),
            text=text[offset:end],
            offset=offset,
            total_characters=len(text),
            next_offset=end if end < len(text) else None,
        )
