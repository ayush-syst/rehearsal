import argparse
import asyncio

import uvicorn

from .config import Config
from .copies import take_snapshot
from .meko import Meko
from .server import build
from .service import Service
from .shop import open_shop


def main():
    parser = argparse.ArgumentParser(prog="rehearsal")
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup", help="build the demo shop")
    setup.add_argument("--orders", type=int, default=4_000_000)
    commands.add_parser("snapshot", help="copy the real database again")
    serve = commands.add_parser("serve", help="start the MCP server and the web page")
    serve.add_argument("--port", type=int, default=8800)
    args = parser.parse_args()

    cfg = Config()
    if args.command == "setup":
        asyncio.run(open_shop(cfg, args.orders))
    elif args.command == "snapshot":
        asyncio.run(take_snapshot(cfg))
    else:
        service = Service(cfg, Meko.from_env())
        print(f"Agents connect to  http://127.0.0.1:{args.port}/mcp")
        print(f"Review notes at    http://127.0.0.1:{args.port}/#key={service.reviewer_key}",
              flush=True)
        uvicorn.run(build(service).web, host="127.0.0.1", port=args.port, log_level="warning")
