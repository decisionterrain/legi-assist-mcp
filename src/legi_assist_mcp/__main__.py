import argparse
import os
from contextlib import closing
from pathlib import Path

from mcp.server.transport_security import TransportSecuritySettings

from .data import Data
from .files import Files
from .server import create_server


def main() -> None:
    parser = argparse.ArgumentParser(prog="legi-assist-mcp", description="Serve local Legi-Assist exports.")
    parser.add_argument(
        "--data-dir",
        default=os.getenv("LEGI_ASSIST_DATA_DIR"),
        help="Legi-Assist data directory (or set LEGI_ASSIST_DATA_DIR)",
    )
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
