import argparse
import asyncio
import json
import logging
import shutil
import sys
from pathlib import Path

import uvicorn

from .config import Config
from .copies import take_snapshot
from .meko import Meko
from .server import WEB, build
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


async def write_recording(service, folder):
    """The same page over the same addresses, with files where the server would answer."""
    shutil.copytree(WEB, folder, dirs_exist_ok=True)
    runs = folder / "api" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    journal = service.journal()
    notes = {"waiting": await service.waiting(), "approved": await service.approved()}
    for name, content in (("journal", journal), ("notes", notes), ("live", {"recorded": True})):
        (folder / "api" / name).write_text(json.dumps(content), encoding="utf-8")
    for entry in journal:
        if entry["kind"] == "run":
            shutil.copy(service.cfg.data_dir / "runs" / f"{entry['run']}.json", runs / entry["run"])
    print(f"Wrote {folder}")


def main():
    parser = argparse.ArgumentParser(prog="rehearsal")
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup", help="build the demo shop")
    setup.add_argument("--orders", type=int, default=2_000_000)
    commands.add_parser("snapshot", help="copy the real database again")
    check = commands.add_parser("check", help="fail unless this SQL passed its rehearsal")
    check.add_argument("files", nargs="+")
    release = commands.add_parser("release", help="apply a file that passed to the real database")
    release.add_argument("file", type=Path)
    export = commands.add_parser("export", help="write the page and its runs as plain files")
    export.add_argument("folder", type=Path)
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
    elif args.command == "release":
        try:
            asyncio.run(Service(cfg, None).release(args.file.read_text(encoding="utf-8")))
        except NotAllowed as e:
            sys.exit(f"STOP  {args.file}: {e}")
        print(f"Released {args.file}")
    elif args.command == "export":
        asyncio.run(write_recording(Service(cfg, Meko.from_env()), args.folder))
    elif args.command == "learn":
        asyncio.run(add_documents(args.files))
    else:
        logging.getLogger("httpx").setLevel(logging.WARNING)
        service = Service(cfg, Meko.from_env())
        print(f"Agents connect to  http://127.0.0.1:{args.port}/mcp")
        print(f"Review notes at    http://127.0.0.1:{args.port}/#key={service.reviewer_key}",
              flush=True)
        uvicorn.run(build(service).web, host="127.0.0.1", port=args.port, log_level="warning")
