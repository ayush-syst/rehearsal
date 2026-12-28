"""E1 in SPEC.md: two agents over MCP and one person on the web page."""

import httpx
import pytest
from mcp import Client
from mcp.types import Implementation

from rehearsal.server import build
from rehearsal.service import Service

BAD = "alter table orders add column gift_note text;"
GOOD = "set lock_timeout = '200ms';\n" + BAD


@pytest.fixture
def service(cfg, meko):
    return Service(cfg, meko)


def agent(service, name):
    return Client(build(service).mcp, client_info=Implementation(name=name, version="1"))


async def test_e1_one_agent_learns_a_person_approves_another_agent_is_told(service):
    async with agent(service, "claude-code") as one:
        tools = {t.name for t in (await one.list_tools()).tools}
        assert tools == {"brief", "rehearse"}  # L0: nothing here releases, M4: or approves
        brief = (await one.call_tool(
            "brief", {"task": "Gift notes on orders", "kind": "add a column",
                      "tables": ["orders"]})).structured_content
        assert brief["notes"] == []
        made_up = await one.call_tool("rehearse", {"change": "0003", "sql": GOOD, "why": "trying"})
        assert made_up.is_error and "Call `brief` first" in made_up.content[0].text
        for sql in (BAD, GOOD):
            result = (await one.call_tool("rehearse", {
                "change": brief["change"], "sql": sql, "why": "trying"})).structured_content
        assert result["passed"] and "lock_timeout" in result["note"]

    web = httpx.AsyncClient(
        transport=httpx.ASGITransport(build(service).web), base_url="http://127.0.0.1:8800")
    async with web:
        [note] = (await web.get("/api/notes")).json()["waiting"]
        url = f"/api/notes/{note['id']}/approve"
        assert (await web.post(url)).status_code == 403
        assert (await web.post(url, headers={"x-reviewer-key": "nope"})).status_code == 403
        ok = await web.post(url, headers={"x-reviewer-key": service.reviewer_key})
        assert ok.status_code == 200
        assert (await web.get("/api/notes", headers={"host": "evil.example"})).status_code == 400

    async with agent(service, "opencode") as two:
        brief = (await two.call_tool(
            "brief", {"task": "Store a delivery window", "kind": "add a column",
                      "tables": ["orders"]})).structured_content
    [note] = brief["notes"]
    assert note["by"] == "claude-code" and "lock_timeout" in note["text"]
