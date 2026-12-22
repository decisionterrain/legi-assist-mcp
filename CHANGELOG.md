# Changelog

## 0.1.0

First public release of the independent MCP adapter for the [Maryland State Innovation Team’s Legi-Assist](https://github.com/Maryland-State-Innovation-Team/Legi-Assist).

- Explore local sessions, agency profiles, bills, committee assignments, hearing times and record activity through six read-only tools.
- Search for crossfiles and discover documents outside the bill index. Read paginated PDF extractions and clearly labeled AI reconstructions.
- Run `legi-assist-mcp --check-data` to validate export structure and inspect local coverage before connecting a client.
- Connect over stdio or loopback Streamable HTTP. The README includes Codex, Claude Desktop, Cursor and Docker examples.

Requires Python 3.11+ on macOS or Linux and a separate Legi-Assist data directory. The server never downloads legislative data. HTTP has no authentication and is intended for local use.
