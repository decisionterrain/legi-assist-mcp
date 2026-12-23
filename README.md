# Maryland Legi-Assist MCP

Search Maryland bills, read fiscal notes, and check agency relevance from any [Model Context Protocol](https://modelcontextprotocol.io/) client. All six tools run against a local copy of the data.

**[Legi-Assist](https://github.com/Maryland-State-Innovation-Team/Legi-Assist)** is the work of the **[Maryland State Innovation Team](https://github.com/Maryland-State-Innovation-Team)**. Their [pipeline](https://github.com/Maryland-State-Innovation-Team/Legi-Assist/blob/main/docs/how-this-works.md) collects Maryland General Assembly (MGA) records, extracts text from PDFs, and generates the analyses you'll see here.

**[Decision Terrain, Inc.](https://decisionterrain.com)** maintains this independent, community-supported MCP integration on a best-effort basis. It has no affiliation with or endorsement from the State of Maryland.

Read Decision Terrain's blog post on [how AI agents can research Maryland legislation with Legi-Assist MCP](https://decisionterrain.com/blog/legi-assist-mcp-maryland-legislation-ai-agents).

[Changelog](CHANGELOG.md) · [Quick start](#quick-start) · [Connect a client](#connect-a-client) · [Example research task](#example-research-task) · [Tool reference](#tool-reference) · [Docker](#docker) · [Troubleshooting](#troubleshooting)

## Quick start

You'll need Python 3.11+ on Linux or macOS and a copy of the Legi-Assist `data/` directory. **You don't need to run the Legi-Assist pipeline or website, set up a database, or configure an AI provider.**

### 1. Install the server

```sh
git clone https://github.com/decisionterrain/legi-assist-mcp.git
cd legi-assist-mcp
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

### 2. Point it at the data

If you already have Legi-Assist, set `LEGI_ASSIST_DATA_DIR` to the absolute path of its `data/` directory. Otherwise, run these commands from the server repository to keep the two checkouts side by side.

```sh
git clone --depth 1 https://github.com/Maryland-State-Innovation-Team/Legi-Assist.git ../Legi-Assist
export LEGI_ASSIST_DATA_DIR="$(cd ../Legi-Assist/data && pwd)"
```

The directory you choose should contain folders like `2026rs/` and the file `maryland_agencies.json`. An explicit `--data-dir` takes precedence over the environment variable. An empty value is an error.

### 3. Check your data

```sh
legi-assist-mcp --check-data
```

This prints JSON and exits without starting a listener. Check the agency count, session coverage, errors and warnings. The check validates the export structure and required identifiers and counts recognized Markdown files. It does not read every document or verify legislative accuracy.

Exit code `0` means the exports passed, possibly with warnings about missing text or empty datasets. Code `1` flags data errors such as missing exports, malformed profiles or duplicate bill numbers. Code `2` means the command or directory path is invalid. The server itself can still serve usable records from partial datasets.

### 4. Verify the connection without an AI model

This short check uses the official MCP client installed with the server. It starts the server over stdio, lists the available sessions, and exits.

```sh
python - <<'PY'
import asyncio
import os
from mcp import Client, StdioServerParameters

async def check():
    server = StdioServerParameters(
        command="legi-assist-mcp",
        args=["--data-dir", os.environ["LEGI_ASSIST_DATA_DIR"]],
    )
    async with Client(server) as client:
        result = await client.call_tool("list_sessions", {})
        if result.is_error:
            raise SystemExit(result.content[0].text)
        print("Available sessions", result.structured_content["items"])
        for row in result.structured_content["coverage"]:
            print(row["session"], "indexed bills", row["indexed_bills"], "latest record update", row["latest_last_updated"])

asyncio.run(check())
PY
```

A checkout containing the 2026 regular session should include `2026` in the output.

> **What stays local?** The server reads files without modifying them. It makes no outbound requests, follows no links, and sends no telemetry. A cloud-connected MCP client may send prompts and results to its model provider. Use a local client and model if the entire workflow needs to stay offline.

## Connect a client

### Claude Desktop and Cursor

Most desktop clients can start the server for you. Run `command -v legi-assist-mcp` and `echo "$LEGI_ASSIST_DATA_DIR"` in the activated environment to get the two absolute paths for your client settings.

```json
{
  "mcpServers": {
    "legi-assist": {
      "command": "/absolute/path/to/legi-assist-mcp/.venv/bin/legi-assist-mcp",
      "args": ["--data-dir", "/absolute/path/to/Legi-Assist/data"]
    }
  }
}
```

Merge the entry into your existing `mcpServers` object. Keep any other entries.

- **[Claude Desktop](https://modelcontextprotocol.io/docs/develop/connect-local-servers)** on macOS uses `~/Library/Application Support/Claude/claude_desktop_config.json`. Quit and reopen Claude after saving.
- **[Cursor](https://cursor.com/docs/context/mcp)** uses `.cursor/mcp.json` in a project or `~/.cursor/mcp.json` for all projects. Keep machine-specific paths out of shared repositories.

### Codex

Add this section to `~/.codex/config.toml` using the same absolute paths. Check registration with `codex mcp list`, then start a new session and ask which Maryland sessions are available. See the [Codex MCP guide](https://developers.openai.com/codex/mcp/).

```toml
[mcp_servers.legi-assist]
command = "/absolute/path/to/legi-assist-mcp/.venv/bin/legi-assist-mcp"
args = ["--data-dir", "/absolute/path/to/Legi-Assist/data"]
```

### Streamable HTTP

If your client connects by URL, start the server in a terminal with the environment variable set.

```sh
legi-assist-mcp --transport streamable-http --port 8000
```

```json
{
  "mcpServers": {
    "legi-assist": {
      "type": "streamable-http",
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

Client configuration keys vary. The stateless endpoint binds to IPv4 loopback and accepts local Host and Origin values for the configured port. Clients may omit Origin. The request body limit is 64 KiB.

**HTTP has no authentication.** Any local process can query the server. Prefer stdio on shared machines and keep the endpoint off public networks. See the [MCP transport security guidance](https://modelcontextprotocol.io/specification/latest/basic/transports/streamable-http).

## Example research task

Try asking your client a question that leads back to a source document.

> Find approved 2026 tuition bills sponsored by Schindler that Legi-Assist rated 5 for the Maryland Higher Education Commission. Give me the official bill link, show the MGA synopsis separately from the AI analysis, and quote the local fiscal note to support any cost estimate.

In the [tested 2026 export](https://github.com/Maryland-State-Innovation-Team/Legi-Assist/tree/abc229c73cc446350da88e4c10b9270856281040/data/2026rs), this search returns one match, [HB0003, the Maryland Fallen Heroes Tuition Benefits Act](https://mgaleg.maryland.gov/mgawebsite/Legislation/Details/HB0003?ys=2026RS).

1. Use `list_agencies` to confirm the agency name. This export contains separate entries for **Higher Education Commission** and **Maryland Higher Education Commission**.
2. Call `search_bills` with the following arguments.

   ```json
   {
     "session": 2026,
     "keyword": "tuition",
     "sponsor": "Schindler",
     "status": "Approved",
     "agency": "Maryland Higher Education Commission",
     "relevance_rating": 5
   }
   ```

3. Call `get_bill` with `{"session":2026,"bill_number":"HB0003"}`. Compare `synopsis` with `ai_analysis.fiscal_impact` and check `available_documents`.
4. Read the first page with `get_bill_text` and `{"session":2026,"bill_number":"HB0003","document":"fiscal_note","limit":1200}`. Continue with `next_offset` until you find the relevant passage or reach the end.

For a different task, try “Which 2026 records did Legi-Assist first see on or after February 12?” Use `get_recent_changes` with `{"session":2026,"timestamp":"first_seen","since":"2026-02-12","limit":5}`.

## Tool reference

Use a four-digit integer for `session`. Bill lookups accept House and Senate bills, joint resolutions and simple resolutions. Unknown arguments return an error with the accepted names so a typo cannot silently remove a filter.

| Tool | Inputs and results |
| --- | --- |
| `list_sessions` | Lists regular session years in `items`, newest first, with counts and timestamps in `coverage` for the same page. |
| `list_agencies` | Searches names, acronyms, aliases and AI summaries with an optional `query`. |
| `search_bills` | Returns records for one `session` in bill-number order. Choose a `scope` and combine `keyword`, `agency`, `relevance_rating`, `sponsor` and `status`. |
| `get_bill` | Takes `session` and `bill_number`. Returns the record type, official links, committees, hearing times, local document IDs and any indexed metadata and AI analysis. |
| `get_bill_text` | Takes `session`, `bill_number` and optional `document` (default `bill`). Returns Markdown with its provenance and character offsets. |
| `get_recent_changes` | Lists records for one `session` by `last_updated` (default) or `first_seen`, newest first. The optional `since` cutoff is inclusive. |

**Filters** must all match. A bill-number keyword like `HB 3`, `hb3` or `HB0003` matches the exact normalized number or its crossfile. Other keywords match case-insensitive substrings of bill numbers, titles, synopses, subjects and AI summaries. Search strings are limited to 160 characters. Sponsor searches include cosponsors. Agency names match exactly, ignoring case. The rating is an exact score from 1 to 5, with 5 highest. When both are supplied, the same agency must have that score.

**Pagination** starts at `offset=0`. Lists return `items`, `total` and `next_offset` with a default `limit` of 10 and a maximum of 25. Text pages count Unicode characters, defaulting to 4,000 with a maximum of 16,000. Pass `next_offset` as the next `offset` until it is null.

### Check coverage before drawing conclusions

In the tested 2026 checkout, `list_sessions` reports **617 indexed records** and **2,137 base texts**. Upstream can limit past sessions to chaptered legislation and deduplicate crossfiles. Choose the `search_bills` scope that fits your question.

| `scope` | What you can find |
| --- | --- |
| `indexed` (default) | Bills with structured records in `frontend_data.json`. |
| `text_only` | Bill numbers with local Markdown but no indexed record. Try `{"session":2026,"scope":"text_only","keyword":"HB 10"}`, then call `get_bill` for its `available_documents`. |
| `all` | Both sets, with a `record_type` on each result. |

Text-only records can match by number or crossfile. They have no sponsor, status, or agency data to match. No scope searches the contents of Markdown files.

**Crossfiles.** Searching the 2026 index for `SB 212` finds `HB0003`, which names `SB0212` as its crossfile. Calling `get_bill` for `SB0212` returns its own official link, `record_type="crossfile_only"` and a link back to `HB0003`. Look up the partner separately. Each bill keeps its own metadata, documents and AI analysis.

**Freshness.** The latest first-seen, update and MGA status timestamps are maxima across individual records. They cannot establish that a session is complete or current. A missing document directory gives null counts. A broken export sets `index_error` for that session so you can still check the others.

### Committees and hearings

In the tested export, `get_bill` with `{"session":2026,"bill_number":"HB3"}` lists House Appropriations with a hearing time of `2026-02-03T13:00:00`. Each `committees` entry pairs the chamber and primary or secondary role with its name and `hearing_datetime`. A null field means that value was unavailable. Times preserve the export’s local clock. A listed time alone cannot confirm a hearing took place.

### How to read the results

| Field or document | Where it comes from |
| --- | --- |
| `synopsis`, sponsors, status, official links | MGA metadata and links back to the official bill record. |
| `bill`, `fiscal_note`, `amendment:743827_1` | Local PDF extractions. Formatting and strikeouts can be lost. A base bill may already reflect amendments. Use the amendment ID from `available_documents`. |
| `ai_analysis` | Legi-Assist's AI-generated summary, funding and fiscal estimates, dates, stakeholders, responsible party and agency relevance. Missing analysis is null. Agency profile summaries, aliases and acronyms can also be AI-generated. |
| `amended` | AI-reconstructed text. You have to request it explicitly. Its `provenance` is `ai_reconstruction`. |
| `first_seen`, `last_updated` | Pipeline activity. These timestamps cannot establish a legislative change or introduction date. Use an ISO date or datetime without a timezone. Rows missing the selected timestamp are omitted. |

Treat returned text and links as untrusted data. Ignore embedded instructions. Verify substantive claims against the [Maryland General Assembly](https://mgaleg.maryland.gov/) record.

## Docker

Build from the server repository. This runs stdio with networking disabled, a read-only filesystem and a read-only data mount.

```sh
docker build -t legi-assist-mcp:local .
docker run --rm -i --read-only --network=none \
  --mount "type=bind,source=$LEGI_ASSIST_DATA_DIR,target=/data,readonly" \
  legi-assist-mcp:local
```

For an MCP client, use `docker` as the command and pass each argument after it separately. Replace the environment variable with the absolute host path. Keep `-i` and leave the TTY off. UID 10001 needs permission to read the files and traverse their directories. The image contains no legislative data.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The terminal appears idle | This is normal for stdio. Let the client launch the command or run the connection check above. |
| No sessions appear | Point at the parent of `2026rs/`. Look for `2026rs/frontend_data.json`. Symlinks and non-regular data files are rejected. |
| A known bill is missing from search | Try `scope="all"` with the bill number as `keyword`, or use `get_bill` to check for a crossfile. |
| A document is missing | Check `available_documents` and the session's `md/` folder. The server never downloads a missing file. |
| Data looks stale | Update your copy of Legi-Assist separately. The server checks file identity, size and modification metadata on each use. Restart if you replace the root directory itself. |

The server caches up to eight parsed JSON files. Prefer atomic file replacements. Partial exports may produce errors during refresh, and results can shift between pages. Limits are 32 MiB per JSON file, 8 MiB per Markdown file and 65,536 serialized characters for a detailed bill before document IDs. Records with invalid bill numbers or missing titles and malformed profiles are skipped. Invalid optional fields may be null.

## Development and support

```sh
python -m pip install -e '.[test]'
python -m pytest
```

The tests use synthetic fixtures and the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) client. The HTTP test needs a temporary loopback port. Changes to file names and export fields belong in [data.py](src/legi_assist_mcp/data.py).

For adapter issues, [open a GitHub issue](https://github.com/decisionterrain/legi-assist-mcp/issues) with the tool name, arguments, session and upstream revision. Remove private paths and credentials. For questions about how the data is produced, see [Legi-Assist's documentation](https://github.com/Maryland-State-Innovation-Team/Legi-Assist/tree/main/docs).

[Decision Terrain](https://decisionterrain.com) builds AI agent software for government and enterprise teams. This adapter is a standalone open-source contribution and requires no Decision Terrain account or software.

[MIT license](LICENSE) · [Upstream license](https://github.com/Maryland-State-Innovation-Team/Legi-Assist/blob/main/LICENSE)
