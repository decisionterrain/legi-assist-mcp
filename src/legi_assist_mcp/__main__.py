import argparse
import json
import os
from contextlib import closing
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from .data import Data
from .files import Files
from .server import create_server


def check_data(data: Data) -> int:
    errors = []
    warnings = []
    try:
        agencies = len(data.agencies())
        if not agencies:
            warnings.append("No agency profiles found.")
    except ToolError as exc:
        agencies = None
        errors.append(f"Agency export: {exc}")
    sessions = []
    try:
        years = data.sessions(include_missing=True)
    except ToolError as exc:
        years = []
        errors.append(str(exc))
    if not years:
        errors.append("No regular session directories found. Point --data-dir at Legi-Assist/data.")
    for year in years:
        coverage = data.coverage(year)
        sessions.append(coverage.model_dump())
        if coverage.index_error:
            errors.append(f"{year}: {coverage.index_error}")
        elif not coverage.indexed_bills:
            warnings.append(f"{year}: No indexed records.")
        if not coverage.bill_texts:
            warnings.append(f"{year}: No local bill texts found.")
    print(
        json.dumps(
            {"agencies": agencies, "sessions": sessions, "errors": errors, "warnings": warnings}, indent=2
        )
    )
    return int(bool(errors))


def main() -> None:
    parser = argparse.ArgumentParser(prog="legi-assist-mcp", description="Serve local Legi-Assist exports.")
    parser.add_argument(
        "--data-dir",
        default=os.getenv("LEGI_ASSIST_DATA_DIR"),
        help="Legi-Assist data directory (or set LEGI_ASSIST_DATA_DIR)",
    )
    parser.add_argument("--check-data", action="store_true", help="Validate exports, print JSON and exit")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--port", type=int, default=8000, help="Loopback HTTP port (default 8000)")
    args = parser.parse_args()
    if not args.data_dir:
        parser.error("Specify --data-dir or set LEGI_ASSIST_DATA_DIR.")
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    try:
        files = Files(Path(args.data_dir))
    except OSError:
        parser.error("Cannot open the data directory. Check permissions and use a real directory.")
    with closing(files):
        if args.check_data:
            raise SystemExit(check_data(Data(files, strict=True)))
        server = create_server(Data(files))
        if args.transport == "stdio":
            server.run("stdio")
        else:
            hosts = [f"127.0.0.1:{args.port}", f"localhost:{args.port}"]
            if args.port == 80:
                hosts.extend(["127.0.0.1", "localhost"])
            server.run(
                "streamable-http",
                host="127.0.0.1",
                port=args.port,
                stateless_http=True,
                json_response=True,
                max_request_body_size=65536,
                transport_security=TransportSecuritySettings(
                    allowed_hosts=hosts,
                    allowed_origins=[f"http://{host}" for host in hosts],
                ),
            )


if __name__ == "__main__":
    main()
