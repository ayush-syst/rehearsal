"""One small server: MCP tools for agents at /mcp, and the reviewer's page at /."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route
from starlette.staticfiles import StaticFiles

from .meko import MekoError
from .service import NotAllowed

WEB = Path(__file__).parent / "web"
HOSTS = ["127.0.0.1", "localhost"]

INSTRUCTIONS = """\
Practise a database change on a full copy of the shop, with customers using it, before it
goes to the real database.

1. Call `brief` before you write any SQL. It returns what this team has learned.
2. Call `rehearse` with your SQL. If it fails, read the reasons, change the SQL, try again.
3. Hand over the exact SQL that passed. A person releases it.
"""


@dataclass
class App:
    mcp: MCPServer
    web: Starlette


def agent_name(ctx):
    params = ctx.session.client_params
    return params.client_info.name if params else "unknown"


def build(service):
    server = MCPServer("rehearsal", instructions=INSTRUCTIONS, log_level="WARNING")

    @server.tool()
    async def brief(
        task: str, kind: str, ctx: Context, tables: list[str] | None = None
    ) -> dict[str, Any]:
        """Start a change. Say what it is for, which tables it touches, and in `kind` what you
        plan to do, in general words and without names, such as "rename a column" or "add a
        foreign key". Returns a change id, and the notes and documents this team has on those
        tables and on that kind of change. Call it before writing SQL."""
        return await service.brief(agent_name(ctx), task, tables or [], kind)

    @server.tool()
    async def rehearse(
        change: str, sql: str, why: str, ctx: Context,
        drops: list[str] | None = None, trial: bool = False,
    ) -> dict[str, Any]:
        """Run SQL on a full copy of the database while customers are shopping. Returns whether it
        passed, and if not, what happened to the customers. `change` is the id that `brief`
        returned. `why` is one or two sentences on your reasoning. List tables or columns you
        drop on purpose in `drops`, as "orders" or "orders.note". A statement that hits its own
        lock_timeout is tried again. Set `trial` to true when you are only trying something out
        and this SQL is not the whole change."""
        try:
            return await service.rehearse(agent_name(ctx), change, sql, why, drops or [], trial)
        except NotAllowed as e:
            raise ToolError(str(e)) from e

    async def notes(_):
        try:
            return JSONResponse({"waiting": await service.waiting(),
                                 "approved": await service.approved()})
        except MekoError as e:
            return JSONResponse({"waiting": [], "approved": [], "error": str(e)}, 503)

    async def decide(request):
        action = {"approve": service.approve, "reject": service.reject}.get(
            request.path_params["action"])
        if not action:
            return JSONResponse({"error": "No such action."}, 404)
        try:
            await action(request.path_params["note"], request.headers.get("x-reviewer-key"))
        except NotAllowed as e:
            return JSONResponse({"error": str(e)}, 403)
        except MekoError as e:
            return JSONResponse({"error": str(e)}, 502)
        return JSONResponse({"ok": True})

    async def runs(_):
        return JSONResponse(service.journal())

    async def run(request):
        run_id = request.path_params["run"]
        if not re.fullmatch(r"[0-9a-f]{10}", run_id):
            return JSONResponse({"error": "No such run."}, 404)
        try:
            return JSONResponse(service.report(run_id))
        except FileNotFoundError:
            return JSONResponse({"error": "No such run."}, 404)

    async def live(_):
        if not service.live:
            return JSONResponse(None)
        about, report, people, clock = service.live
        return JSONResponse({
            **about, **report, "now": round(clock(), 3),
            "requests": [[round(r.at, 3), None if r.took is None else round(r.took, 4),
                          r.kind, r.error] for r in people.requests],
        })

    web = server.streamable_http_app()
    web.router.routes.extend([
        Route("/", lambda _: FileResponse(WEB / "index.html")),
        Route("/api/notes", notes),
        Route("/api/notes/{note}/{action:str}", decide, methods=["POST"]),
        Route("/api/journal", runs),
        Route("/api/runs/{run}", run),
        Route("/api/live", live),
    ])
    web.mount("/", StaticFiles(directory=WEB))
    web.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)
    return App(server, web)
