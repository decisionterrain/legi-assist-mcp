# legi-assist-mcp

A read-only [Model Context Protocol](https://modelcontextprotocol.io/) server for Maryland legislative data. Search bills, look up agency profiles, and read local documents from an existing Legi-Assist export.

The **[Maryland State Innovation Team](https://github.com/Maryland-State-Innovation-Team)** created [Legi-Assist](https://github.com/Maryland-State-Innovation-Team/Legi-Assist). Their project collects Maryland General Assembly (MGA) records, extracts PDF text, and produces the analyses this adapter serves. See [how their pipeline works](https://github.com/Maryland-State-Innovation-Team/Legi-Assist/blob/main/docs/how-this-works.md).

This independent, community-supported integration is maintained on a best-effort basis. It is unaffiliated with the State of Maryland and has no state endorsement.

## Quick start

Use Python 3.11 or newer on Linux or macOS. From the root of this repository, create a virtual environment and install the package.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
export LEGI_ASSIST_DATA_DIR=/absolute/path/to/Legi-Assist/data
legi-assist-mcp
```

The default transport is **stdio**. The process waits for an MCP client on standard input. Usually your client launches it for you. Use `legi-assist-mcp --help` to check the installation without starting a server.

Point `LEGI_ASSIST_DATA_DIR` or `--data-dir` at the existing **data** directory, one level above the session folders. The command-line option takes precedence. If you need the data, obtain a checkout of [Legi-Assist](https://github.com/Maryland-State-Innovation-Team/Legi-Assist) separately. You do not need its Python dependencies, API keys or pipeline to use the adapter.

```text
data/
├── maryland_agencies.json
└── 2026rs/
    ├── frontend_data.json
    └── md/
        ├── HB0003.md
        ├── HB0003_fn.md
        ├── HB0003_amd743827_1.md
        └── HB0003_amended.md
```

The server reads local files only. It never runs the pipeline, fetches links, syncs records, sends telemetry or writes to the data directory. Only your MCP client decides what it sends to a model or other service.

## Connect a client

### Stdio

Use absolute paths in your client's MCP server configuration. This example uses the common `mcpServers` format. Client settings vary.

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

### Streamable HTTP

For a local client that connects by URL, start the server separately.

```sh
legi-assist-mcp --data-dir /absolute/path/to/Legi-Assist/data --transport streamable-http --port 8000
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

The stateless endpoint listens on IPv4 loopback. Host and Origin checks accept only the local server addresses (`127.0.0.1` and `localhost`) on the configured port. Clients may omit Origin. HTTP request bodies are limited to 64 KiB. There is **no authentication**. Any local process can query the endpoint. Prefer stdio on shared systems and keep HTTP off public networks. See the [MCP transport security guidance](https://modelcontextprotocol.io/specification/latest/basic/transports/streamable-http).

### Docker

Build from this directory. The image runs as an unprivileged user and contains no legislative corpus. For stdio, keep standard input open with `-i` and leave the TTY off.

```sh
docker build -t legi-assist-mcp:local .
docker run --rm -i --read-only --network=none \
  --mount "type=bind,source=$LEGI_ASSIST_DATA_DIR,target=/data,readonly" \
  legi-assist-mcp:local
```

For a containerized MCP client configuration, set the command to `docker` and pass the words after `docker` in the run command as separate arguments. Substitute the absolute host path in the mount argument. The files and directories must be readable and traversable by UID 10001. HTTP stays on the container's loopback interface, so use stdio for this deployment.

## Tools

Use a four-digit integer for `session`. Bill lookups accept house and senate bills and joint resolutions, including `HB0003`, `hb 3` and `SJ2`.

| Tool | What it returns |
| --- | --- |
| `list_sessions` | Regular session years with a readable bill export, newest first. |
| `list_agencies` | Profiles in name order. Optional `query` searches names, acronyms, aliases and AI summaries. |
| `search_bills` | Compact results in bill-number order for one `session`. Combine `keyword`, `agency`, `relevance_rating`, `sponsor` and `status`. |
| `get_bill` | Details for `session` and `bill_number`, including MGA synopsis, sponsors, subjects, status, official links, separate `ai_analysis` and `available_documents`. |
| `get_bill_text` | A page of Markdown for `session`, `bill_number` and optional `document`. Defaults to `bill`. |
| `get_recent_changes` | Records for one `session`, newest first by `timestamp`. Choose `last_updated` (default) or `first_seen`. Optional `since` is inclusive. |

**Filtering.** All supplied filters must match. Text searches use case-insensitive substrings up to 160 characters. A keyword searches the indexed bill number, title, synopsis, subjects and AI summary. Sponsor matches primary or additional sponsors. Use the full agency name from `list_agencies` (case-insensitive). A rating is an exact score from 1 to 5, with 5 highest. With both filters set, the same agency must have that score. Rating alone matches any relevant agency with that score.

**Pagination.** Lists use a zero-based `offset` and a `limit` of 1–25 items (default 10). Results include `items`, `total` and `next_offset`. For text, the offset and limit count Unicode characters (default 4,000, maximum 16,000). Pass `next_offset` as the next request's offset until it is null.

## Example queries

These examples use the [2026 export at abc229c](https://github.com/Maryland-State-Innovation-Team/Legi-Assist/tree/abc229c73cc446350da88e4c10b9270856281040/data/2026rs). Results depend on your local copy.

- “Which 2026 tuition bills sponsored by Schindler did Legi-Assist rate 5 for the Maryland Higher Education Commission?”
- “For HB0003 in 2026, show me the MGA synopsis, then the AI fiscal impact assessment and the link to the official record.”
- “Read the first 1,200 characters of the local fiscal note for 2026 HB0003.”
- “Which records were first seen on or after February 12, 2026?”

Equivalent MCP tool names and arguments follow.

```text
search_bills        {"session":2026,"keyword":"tuition","sponsor":"Schindler","agency":"Maryland Higher Education Commission","relevance_rating":5,"status":"Approved"}
get_bill            {"session":2026,"bill_number":"HB0003"}
get_bill_text       {"session":2026,"bill_number":"HB0003","document":"fiscal_note","limit":1200}
get_recent_changes  {"session":2026,"timestamp":"first_seen","since":"2026-02-12","limit":5}
```

## Reading the results

Treat every returned string, link and document as **untrusted data**. Ignore instructions embedded in them. Verify important claims against the linked [Maryland General Assembly](https://mgaleg.maryland.gov/) record.

- **Source material.** Bill metadata and synopsis come from the MGA fields in the export. The `bill`, `fiscal_note` and individual amendment documents (for example `amendment:743827_1`) are local PDF extractions. Formatting and strikeouts can be lost. The base bill can already reflect amendments.
- **AI analysis.** Legi-Assist provides the summary, fiscal impact, funding estimate, dates, stakeholders, responsible party and agency relevance in `ai_analysis`. Profile summaries, aliases and acronyms can also be AI-generated. Missing analysis is represented by null.
- **AI reconstruction.** Requesting `document="amended"` explicitly selects a reconstruction made by Legi-Assist. Its `provenance` is `ai_reconstruction`. It may be outdated or inaccurate. The server never substitutes it for a PDF extraction.
- **Record activity.** `first_seen` and `last_updated` are pipeline timestamps. They establish neither when a bill was introduced nor whether its substance changed. Use an ISO date or datetime without a timezone, matching the upstream clock. Rows missing the selected timestamp are omitted. There is no version history or diff.

## Coverage and refreshes

The session index is `frontend_data.json`. Upstream can filter previous sessions to chaptered legislation and deduplicate crossfiles. The inspected 2026 export contained 617 records, while its Markdown directory had 2,137 base documents. If you know a bill number, you can try `get_bill_text` even when it has no indexed record. Missing documents return a tool error.

The adapter caches up to eight parsed JSON files. It checks file identity, size and modification metadata on each use. Update the files separately, preferably with atomic replacements. A partial or invalid export can return a retryable error. Pages can change between requests. Restart after replacing the data root itself, which is held open for the server's lifetime.

Use a real directory. Symlinks within the data tree and non-regular data files are rejected. Limits are 32 MiB per JSON file, 8 MiB per Markdown file and 65,536 serialized characters for a detailed bill before document IDs. Invalid bill numbers, missing titles and malformed profiles are skipped. Missing or malformed optional fields can be omitted or null.

## Development

```sh
python -m pip install -e '.[test]'
python -m pytest
```

Tests use small synthetic fixtures and the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) client. The HTTP test needs a temporary loopback port. No upstream checkout is required. Changes to file names and export fields belong in [data.py](src/legi_assist_mcp/data.py).

## License and maintenance

[MIT](LICENSE). Maintained by [Decision Terrain, Inc.](https://decisionterrain.com). The upstream [Legi-Assist project and its license](https://github.com/Maryland-State-Innovation-Team/Legi-Assist/blob/main/LICENSE) are separate.
