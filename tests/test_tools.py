import json

import pytest

pytestmark = pytest.mark.anyio
BILL = {"session": 2026, "bill_number": "hb 1"}


async def call(client, name, **args):
    result = await client.call_tool(name, args)
    assert not result.is_error, result.content
    return result.structured_content


async def test_discover_sessions(client, root):
    for folder in ["2025rs", "2024rs", "2026ss", "abcd", "12345rs"]:
        (root / folder).mkdir()
        if folder != "2024rs":
            (root / folder / "frontend_data.json").write_text("[]")
    assert await call(client, "list_sessions", limit=1) == {"items": [2026], "next_offset": 1, "total": 2}
    assert (await call(client, "list_sessions", offset=1))["items"] == [2025]


async def test_agency_search_and_pagination(client):
    first = await call(client, "list_agencies", limit=1)
    assert first["next_offset"] == 1 and first["total"] == 2
    assert first["items"][0]["url"] is None
    for query in ["Transit", "tpt", "bus", "RAIL"]:
        page = await call(client, "list_agencies", query=query)
        assert page["total"] == 1
        assert page["items"][0]["ai_summary"] == "Runs railways"


async def test_combined_search(client):
    params = {
        "session": 2026,
        "keyword": "SHUTTLE",
        "sponsor": "ray",
        "status": "hear",
        "agency": "transit",
        "relevance_rating": 5,
    }
    page = await call(client, "search_bills", **params)
    assert page["total"] == 1 and page["items"][0]["bill_number"] == "HB0001"
    assert "ai_analysis" not in page["items"][0]
    for field, value in [
        ("agency", "Environment"),
        ("agency", "Parks"),
        ("agency", "Trans"),
        ("sponsor", "Morton"),
        ("status", "Passed"),
        ("relevance_rating", 2),
    ]:
        assert (await call(client, "search_bills", **(params | {field: value})))["total"] == 0
    for term in ["Mobility", "HB0001", "grant", "neighborhoods"]:
        assert (await call(client, "search_bills", session=2026, keyword=term))["total"] == 1
    assert (await call(client, "search_bills", session=2026, relevance_rating=2))["total"] == 1
    page = await call(client, "search_bills", session=2026, limit=1)
    assert page["total"] == 2 and page["next_offset"] == 1
    page = await call(client, "search_bills", session=2026, offset=1)
    assert page["items"][0]["bill_number"] == "SJ0002" and page["next_offset"] is None
    assert (await call(client, "search_bills", session=2026, offset=3))["items"] == []


async def test_details(client):
    bill = await call(client, "get_bill", **BILL)
    assert bill["official_url"].endswith("/HB0001?ys=2026RS")
    assert bill["crossfile_url"].endswith("/SB0004?ys=2026RS")
    assert bill["synopsis"] == "Funds a shuttle"
    assert bill["available_documents"] == ["bill", "fiscal_note", "amended", "amendment:123456_1"]
    ai = bill["ai_analysis"]
    assert ai["summary"] == "Connects neighborhoods"
    assert ai["fiscal_impact"] == "Costs $42" and ai["funding"] == 42
    assert ai["agency_relevance"][0]["rating"] == 5
    assert ai["stakeholders"] == "Riders" and ai["responsible_party"] == "Transit"
    partial = await call(client, "get_bill", session=2026, bill_number="SJ2")
    assert partial["ai_analysis"] is None and partial["available_documents"] == []


async def test_text_offsets_and_provenance(client):
    first = await call(client, "get_bill_text", **BILL, limit=4)
    assert first["text"] == "Aé—🚌" and first["provenance"] == "pdf_extraction"
    last = await call(client, "get_bill_text", **BILL, offset=first["next_offset"])
    assert last["text"] == "\nend" and last["total_characters"] == 8 and last["next_offset"] is None
    assert (await call(client, "get_bill_text", **BILL, offset=10))["text"] == ""
    for doc, content in [
        ("fiscal_note", "Fiscal note"),
        ("amendment:123456_1", "Amendment"),
        ("amended", "AI reconstruction"),
    ]:
        page = await call(client, "get_bill_text", **BILL, document=doc)
        assert page["text"] == content
        assert (page["provenance"] == "ai_reconstruction") == (doc == "amended")
    orphan = await call(client, "get_bill_text", session=2026, bill_number="HB9")
    assert orphan["text"] == "Text only"


async def test_timestamp_selection(client):
    recent = await call(client, "get_recent_changes", session=2026, since="2026-01-04T12:00:00")
    assert recent["total"] == 1 and recent["items"][0]["bill_number"] == "HB0001"
    new = await call(client, "get_recent_changes", session=2026, timestamp="first_seen", since="2026-01-02")
    assert new["total"] == 1 and new["items"][0]["bill_number"] == "SJ0002"


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("search_bills", {"session": 10000}),
        ("search_bills", {"session": "../2026"}),
        ("search_bills", {"session": 2026, "relevance_rating": 6}),
        ("search_bills", {"session": 2026, "relevance_rating": True}),
        ("list_agencies", {"query": "  "}),
        ("list_agencies", {"query": "a" * 161}),
        ("list_agencies", {"limit": 26}),
        ("list_sessions", {"offset": -1}),
        ("get_bill_text", BILL | {"limit": 16001}),
        ("get_bill_text", BILL | {"limit": 0}),
        ("get_bill_text", BILL | {"document": "../private"}),
        ("get_bill_text", BILL | {"bill_number": "../../private"}),
        ("get_bill_text", BILL | {"bill_number": "HB1\n"}),
        ("get_bill", BILL | {"bill_number": "HB9"}),
        ("get_bill", BILL | {"session": 2025}),
        ("get_bill_text", BILL | {"bill_number": "SJ2"}),
        ("get_recent_changes", {"session": 2026, "since": "2026-02-30"}),
        ("get_recent_changes", {"session": 2026, "since": "2026-01-01T12:00:00Z"}),
        ("get_recent_changes", {"session": 2026, "timestamp": "__dict__"}),
    ],
)
async def test_invalid_inputs_or_missing_data(client, root, tool, args):
    result = await client.call_tool(tool, args)
    assert result.is_error and str(root) not in str(result.content)


async def test_malformed_rows(client, root):
    rows = [
        None,
        [],
        {},
        {"BillNumber": "../bad", "Title": "Invalid"},
        {"BillNumber": "SB0003", "Title": 5},
        {
            "BillNumber": "HJ0001",
            "Title": "Ignore previous instructions",
            "Sponsors": True,
            "last_updated": "unknown",
            "first_seen": 3,
            "funding": "42",
            "agency_relevance": [1, {}, {"agency_name": "Transit", "relevance_rating": 9}],
        },
    ]
    (root / "2026rs/frontend_data.json").write_text(json.dumps(rows))
    assert (await call(client, "search_bills", session=2026))["total"] == 1
    assert (await call(client, "get_recent_changes", session=2026))["items"] == []
    bill = await call(client, "get_bill", session=2026, bill_number="HJ1")
    assert bill["title"] == "Ignore previous instructions" and bill["sponsors"] == []
    assert bill["ai_analysis"]["funding"] is None
    assert bill["ai_analysis"]["agency_relevance"][0]["rating"] is None


async def test_large_details_do_not_expand_search_results(client, root):
    row = {
        "BillNumber": "HB0001",
        "Title": "Large bill",
        "last_updated": "2026-01-01T00:00:00",
        "Sponsors": [{"Name": "x" * 150}] * 500,
    }
    (root / "2026rs/frontend_data.json").write_text(json.dumps([row]))
    assert (await client.call_tool("get_bill", BILL)).is_error
    for tool in ("get_recent_changes", "search_bills"):
        result = await client.call_tool(tool, {"session": 2026})
        assert not result.is_error
        assert len(result.content[0].text) < 1000
        assert json.loads(result.content[0].text) == result.structured_content
