"""Translate Legi-Assist's generated exports and Markdown names to tool results."""

import re
from collections import Counter
from datetime import datetime
from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError

from .files import Files
from .models import (
    Agency,
    Analysis,
    Bill,
    BillDetails,
    Committee,
    Relevance,
    SessionCoverage,
    TextPage,
)

SESSION = re.compile(r"([1-9][0-9]{3})rs")
BILL = re.compile(r"[HS][BJS][0-9]{4}")
NUMBER_INPUT = r"^[HhSs][BbJjSs] ?[0-9]{1,4}$"
Scope = Literal["indexed", "text_only", "all"]
INDEX = "frontend_data.json"
DOCUMENTS = {"bill": ".md", "fiscal_note": "_fn.md", "amended": "_amended.md"}
DOCUMENT_IDS = {suffix: key for key, suffix in DOCUMENTS.items()}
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


def _agencies(raw: Any, strict: bool) -> list[Agency]:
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
    if strict and len(profiles) != len(raw):
        raise ToolError(f"{len(raw) - len(profiles)} invalid agency profiles. Check Agency Name.")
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


def _committees(row: dict, number: str) -> list[Committee]:
    origin, opposite = ("House", "Senate") if number.startswith("H") else ("Senate", "House")
    assignments = []
    for chamber, side, hearing_side in (
        (origin, "Origin", "HouseOfOrigin"),
        (opposite, "Opposite", "OppositeHouse"),
    ):
        for position in ("Primary", "Secondary"):
            name = _string(row.get(f"Committee{position}{side}"), 256)
            hearing = _timestamp(row.get(f"HearingDateTime{position}{hearing_side}"))
            if name or hearing:
                assignments.append(
                    Committee(chamber=chamber, role=position.lower(), name=name, hearing_datetime=hearing)
                )
    return assignments


def _bills(raw: Any, year: int, strict: bool) -> dict[str, Bill]:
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
            record_type="indexed",
            title=title,
            status=_string(row.get("Status"), 512),
            primary_sponsor=_string(row.get("SponsorPrimary"), 160),
            official_url=_official_url(year, number),
            first_seen=_timestamp(row.get("first_seen")),
            last_updated=_timestamp(row.get("last_updated")),
            committees=_committees(row, number),
            synopsis=_string(row.get("Synopsis")),
            sponsors=_names(row.get("Sponsors")),
            subjects=_names(row.get("BroadSubjects")) + _names(row.get("NarrowSubjects")),
            chapter=_string(row.get("ChapterNumber"), 32),
            crossfile=crossfile,
            crossfile_url=_official_url(year, crossfile) if crossfile else None,
            status_as_of=_timestamp(row.get("StatusCurrentAsOf")),
            ai_analysis=_analysis(row),
        )
    if strict and len(bills) != len(raw):
        raise ToolError(f"{len(raw) - len(bills)} invalid or duplicate records. Check BillNumber and Title.")
    return dict(sorted(bills.items()))


def normalize_number(bill_number: str) -> str:
    if not re.fullmatch(NUMBER_INPUT, bill_number):
        raise ToolError("Invalid bill number.")
    number = bill_number.upper().replace(" ", "")
    return number[:2] + number[2:].zfill(4)


def _unindexed(year: int, number: str, crossfile: str | None, *, has_text: bool) -> Bill:
    # A crossfile reference establishes a link, never shared metadata or analysis.
    return Bill(
        session=year,
        bill_number=number,
        record_type="text_only" if has_text else "crossfile_only",
        official_url=_official_url(year, number),
        crossfile=crossfile,
        crossfile_url=_official_url(year, crossfile) if crossfile else None,
    )


def _crossfiles(bills: dict[str, Bill]) -> dict[str, str | None]:
    linked = {}
    for b in bills.values():
        if b.crossfile:
            # Don't pick an arbitrary partner for ambiguous upstream references.
            linked[b.crossfile] = b.bill_number if b.crossfile not in linked else None
    return linked


class Data:
    def __init__(self, files: Files, *, strict: bool = False):
        self.strict = strict
        self.files = files

    def sessions(self, *, include_missing: bool = False) -> list[int]:
        years = [
            int(match[1])
            for name in self.files.names()
            if (match := SESSION.fullmatch(name)) and (include_missing or self.files.exists(name, INDEX))
        ]
        return sorted(years, reverse=True)

    def agencies(self) -> list[Agency]:
        return self.files.export("maryland_agencies.json", parse=lambda raw: _agencies(raw, self.strict))

    def bills(self, year: int) -> dict[str, Bill]:
        return self.files.export(f"{year}rs", INDEX, parse=lambda raw: _bills(raw, year, self.strict))

    def _documents(self, year: int, number: str | None = None) -> dict[str, list[str]] | None:
        directory = (f"{year}rs", "md")
        try:
            files = self.files.regular_files(*directory)
        except ToolError:
            return None
        documents = {}
        for name in files:
            prefix, suffix = name[:6], name[6:]
            if (number and prefix != number) or not BILL.fullmatch(prefix):
                continue
            key = DOCUMENT_IDS.get(suffix)
            if match := AMENDMENT.fullmatch(suffix):
                key = f"amendment:{match[1]}"
            if key and (not number or self.files.exists(*directory, name)):
                documents.setdefault(prefix, []).append(key)
        return documents

    def coverage(self, year: int) -> SessionCoverage:
        error = None
        try:
            bills = self.bills(year)
        except ToolError as exc:
            # A partially refreshed export must not hide the other sessions.
            bills = {}
            error = str(exc)
        documents = self._documents(year)
        counts = Counter(key.split(":")[0] for ids in (documents or {}).values() for key in ids)
        return SessionCoverage(
            session=year,
            indexed_bills=len(bills) if not error else None,
            bill_texts=counts["bill"] if documents is not None else None,
            text_only_bills=len(documents.keys() - bills.keys())
            if documents is not None and not error
            else None,
            fiscal_notes=counts["fiscal_note"] if documents is not None else None,
            amendments=counts["amendment"] if documents is not None else None,
            amended_texts=counts["amended"] if documents is not None else None,
            latest_first_seen=max((b.first_seen for b in bills.values() if b.first_seen), default=None),
            latest_last_updated=max((b.last_updated for b in bills.values() if b.last_updated), default=None),
            latest_status_as_of=max((b.status_as_of for b in bills.values() if b.status_as_of), default=None),
            index_error=error,
        )

    def records(self, year: int, scope: Scope) -> list[Bill]:
        bills = self.bills(year)
        if scope == "indexed":
            return list(bills.values())
        documents = self._documents(year)
        if documents is None:
            raise ToolError("Local Markdown directory unavailable.")
        linked = _crossfiles(bills)
        records = dict(bills) if scope == "all" else {}
        for number in documents.keys() - bills.keys():
            records[number] = _unindexed(year, number, linked.get(number), has_text=True)
        return [records[number] for number in sorted(records)]

    def details(self, year: int, bill_number: str) -> BillDetails:
        number = normalize_number(bill_number)
        bills = self.bills(year)
        bill = bills.get(number)
        documents = (self._documents(year, number) or {}).get(number, [])
        if bill is None:
            linked = _crossfiles(bills)
            if not documents and number not in linked:
                raise ToolError("No local record, documents or crossfile reference for this bill.")
            bill = _unindexed(year, number, linked.get(number), has_text=bool(documents))
        available = [key for key in DOCUMENTS if key in documents]
        available.extend(sorted(key for key in documents if key.startswith("amendment:")))
        if len(available) > 100 or len(bill.model_dump_json()) > 65536:
            raise ToolError("Bill details exceed the response limit.")
        return BillDetails(**bill.model_dump(), available_documents=available)

    def text(self, year: int, bill_number: str, document: str, offset: int, limit: int) -> TextPage:
        number = normalize_number(bill_number)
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
