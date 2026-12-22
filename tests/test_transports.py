"""Exercise both CLI transports using the official SDK client."""

import http.client
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

CLI = str(Path(sys.executable).with_name("legi-assist-mcp"))
ARGS = {"session": 2026, "bill_number": "HB0001"}
CALLS = {
    "list_sessions": {},
    "list_agencies": {"query": "Transit"},
    "search_bills": {"session": 2026, "keyword": "grant"},
    "get_bill": ARGS,
    "get_bill_text": ARGS,
    "get_recent_changes": {"session": 2026},
}


async def check_tools(client):
    tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == CALLS.keys()
    assert all(t.annotations.read_only_hint and t.output_schema for t in tools)
    assert all(t.input_schema["additionalProperties"] is False for t in tools)
    results = {}
    for tool, args in CALLS.items():
        unknown = "version" if tool == "get_bill_text" else "keywrod"
        rejected = await client.call_tool(tool, args | {unknown: "unexpected value"})
        assert rejected.is_error and unknown in rejected.content[0].text
        assert "unexpected value" not in rejected.content[0].text
        result = await client.call_tool(tool, args)
        assert not result.is_error, result.content
        assert json.loads(result.content[0].text) == result.structured_content
        results[tool] = result.structured_content
    assert results["list_sessions"]["items"] == [2026]
    assert results["list_sessions"]["coverage"][0]["text_only_bills"] == 1
    assert results["list_agencies"]["items"][0]["name"] == "Transit"
    assert results["search_bills"]["total"] == 1
    assert results["get_bill"]["ai_analysis"]["funding"] == 42
    assert results["get_bill_text"]["text"] == "Aé—🚌\nend"
    assert results["get_recent_changes"]["total"] == 2


@pytest.mark.anyio
async def test_stdio(root):
    params = StdioServerParameters(command=CLI, args=["--data-dir", str(root)])
    async with Client(params) as client:
        await check_tools(client)


@pytest.fixture
def port(root):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [CLI, "--transport", "streamable-http", "--port", str(port)],
        env={**os.environ, "LEGI_ASSIST_DATA_DIR": str(root)},
    )
    try:
        deadline = time.monotonic() + 15
        while process.poll() is None and time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                time.sleep(0.05)
        else:
            pytest.fail("HTTP server failed to start")
        yield port
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.mark.anyio
async def test_streamable_http(port):
    async with Client(f"http://127.0.0.1:{port}/mcp") as client:
        await check_tools(client)
    for headers, expected in [
        ({"Origin": "https://example.org"}, 403),
        ({"Host": "untrusted.example"}, 421),
    ]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/mcp", "{}", {"Content-Type": "application/json", **headers})
            assert conn.getresponse().status == expected
        finally:
            conn.close()


@pytest.mark.parametrize(
    ("args", "env"),
    [
        ([], {}),
        ([], {"LEGI_ASSIST_DATA_DIR": ""}),
        (["--data-dir", ""], {"LEGI_ASSIST_DATA_DIR": "."}),
        (["--data-dir", "missing"], {}),
        (["--data-dir", ".", "--port", "65536"], {}),
    ],
)
def test_bad_configuration(args, env):
    result = subprocess.run([CLI, *args], check=False, env=env, input=b"", capture_output=True, timeout=10)
    assert result.returncode == 2 and b"error:" in result.stderr and not result.stdout


def check_data(root):
    result = subprocess.run(
        [CLI, "--data-dir", str(root), "--check-data", "--transport", "streamable-http"],
        check=False,
        capture_output=True,
        timeout=10,
    )
    return result.returncode, json.loads(result.stdout)


def test_check_data(root):
    path = root / "maryland_agencies.json"
    profiles = json.loads(path.read_text())
    del profiles["invalid"]
    path.write_text(json.dumps(profiles))
    code, report = check_data(root)
    assert code == 0 and report["agencies"] == 2 and report["errors"] == []
    assert report["sessions"][0]["indexed_bills"] == 2
    assert report["sessions"][0]["bill_texts"] == 2


def test_check_data_reports_partial_and_incompatible_exports(root):
    (root / "2025rs").mkdir()
    (root / "2026rs/frontend_data.json").write_text('[{"Number":"HB0001"}]')
    code, report = check_data(root)
    assert code == 1
    assert len(report["errors"]) == 3
    assert "Agency Name" in report["errors"][0]
    assert "BillNumber" in report["sessions"][0]["index_error"]
    assert report["sessions"][1]["index_error"]
    assert report["warnings"]


def test_check_data_empty_directory(tmp_path):
    code, report = check_data(tmp_path)
    assert code == 1 and report["sessions"] == []
    assert any("No regular session" in error for error in report["errors"])
