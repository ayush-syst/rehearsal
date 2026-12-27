import argparse
import asyncio
import logging
import sys
from pathlib import Path

import uvicorn

from .config import Config
from .copies import take_snapshot
from .meko import Meko
from .server import build
from .service import NotAllowed, Service
from .shop import open_shop


async def add_documents(files):
    memory = Meko.from_env()
    for file in files:
        await memory.add_document(file)
        print(f"Added {file}")


def check_files(service, files):
    bad = 0
    for file in files:
        try:
            service.check(Path(file).read_text(encoding="utf-8"))
            print(f"ok    {file}")
        except NotAllowed as e:
            print(f"STOP  {file}: {e}")
            bad = 1
    return bad


def main():
    parser = argparse.ArgumentParser(prog="rehearsal")
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup", help="build the demo shop")
    setup.add_argument("--orders", type=int, default=2_000_000)
    commands.add_parser("snapshot", help="copy the real database again")
    check = commands.add_parser("check", help="fail unless this SQL passed its rehearsal")
    check.add_argument("files", nargs="+")
    learn = commands.add_parser("learn", help="give the team's documents to Meko")
    learn.add_argument("files", nargs="+")
    serve = commands.add_parser("serve", help="start the MCP server and the web page")
    serve.add_argument("--port", type=int, default=8800)
    args = parser.parse_args()

    cfg = Config()
    if args.command == "setup":
        asyncio.run(open_shop(cfg, args.orders))
    elif args.command == "snapshot":
        asyncio.run(take_snapshot(cfg))
    elif args.command == "check":
        sys.exit(check_files(Service(cfg, None), args.files))
    elif args.command == "learn":
        asyncio.run(add_documents(args.files))
    else:
        logging.getLogger("httpx").setLevel(logging.WARNING)
        service = Service(cfg, Meko.from_env())
        print(f"Agents connect to  http://127.0.0.1:{args.port}/mcp")
        print(f"Review notes at    http://127.0.0.1:{args.port}/#key={service.reviewer_key}",
              flush=True)
        uvicorn.run(build(service).web, host="127.0.0.1", port=args.port, log_level="warning")
