import json
from contextlib import closing

import pytest
from mcp import Client

from legi_assist_mcp.data import Data
from legi_assist_mcp.files import Files
from legi_assist_mcp.server import create_server


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "data"
    md = root / "2026rs" / "md"
    md.mkdir(parents=True)
    agencies = {
        "Transit": {
            "Agency Name": "Transit",
            "Acronym": "TPT",
            "Alias": "Bus Office",
            "Summary": "Runs railways",
            "URL": "https://example.org/",
        },
        "Environment": {"Agency Name": "Environment", "URL": "javascript:alert(1)"},
        "invalid": None,
    }
    (root / "maryland_agencies.json").write_text(json.dumps(agencies))
    bills = [
        {
            "BillNumber": "SJ0002",
            "Title": "Forest conservation",
            "Status": "Passed",
            "Sponsors": None,
            "first_seen": "2026-01-02T11:30:00",
            "last_updated": "2026-01-03T10:00:00",
        },
        {
            "BillNumber": "HB0001",
            "Title": "Transit grant",
            "SponsorPrimary": "Delegate Park",
            "Sponsors": [None, {"Name": "Delegate Park"}, {"Name": "Delegate Ray"}],
            "Status": "Committee hearing",
            "ChapterNumber": "CH0123",
            "CrossfileBillNumber": "SB0004",
            "Synopsis": "Funds a shuttle",
            "BroadSubjects": [{"Name": "Mobility"}],
            "bill_summary": "Connects neighborhoods",
            "fiscal_impact_summary": "Costs $42",
            "responsible_party": "Transit",
            "stakeholders": "Riders",
            "funding": 42,
            "start_year": 2026,
            "agency_relevance": [
                {
                    "agency_name": "Transit",
                    "is_relevant": True,
                    "relevance_rating": 5,
                    "relevance_explanation": "Runs the service",
                },
                {"agency_name": "Environment", "is_relevant": True, "relevance_rating": 2},
                {"agency_name": "Parks", "is_relevant": False, "relevance_rating": 5},
            ],
            "first_seen": "2026-01-01T03:30:00.123456",
            "last_updated": "2026-01-04T12:00:00",
        },
    ]
    (md.parent / "frontend_data.json").write_text(json.dumps(bills))
    for name, text in {
        "HB0001.md": "Aé—🚌\nend",
        "HB0001_fn.md": "Fiscal note",
        "HB0001_amd123456_1.md": "Amendment",
        "HB0001_amended.md": "AI reconstruction",
        "HB0009.md": "Text only",
        "private.md": "never returned",
    }.items():
        (md / name).write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def data(root):
    with closing(Files(root)) as files:
        yield Data(files)


@pytest.fixture
async def client(data):
    async with Client(create_server(data)) as client:
        yield client
