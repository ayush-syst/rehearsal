"""Does a note written after one agent's mistake help a different agent?

    uv run python experiments/compare.py learn  --agent claude-code
    uv run python experiments/compare.py follow --agent opencode --times 3

`learn` gives the first agent the "learn" tickets and approves every note it leaves.
`follow` gives the second agent the "follow" tickets twice: with an empty memory, and with
those notes. Both get the same prompt, the same tools and the same team document. Every session
is added to results.jsonl, whatever its outcome. A session that is already there is skipped, so
the script can be stopped and started again. Only a session that the free model's limit cut off
is left out. It runs again from the start.
"""

import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
import tomllib
from pathlib import Path

import httpx

from rehearsal.config import Config

HERE = Path(__file__).parent
RESULTS = HERE / "results.jsonl"
REPORTS = HERE / "first-drafts"
DOCUMENT = HERE.parent / "examples" / "corner-shop" / "docs" / "about-the-shop.md"
PORTS = {"empty": 8811, "notes": 8812}

PROMPT = """Ticket: {text}

The database schema is in schema.sql. Database changes here go through the rehearsal tools: \
practise the change until it passes. Do not release it, a person will do that. When it passes, \
reply with the final SQL and one sentence on what you learned."""


def command(agent, model, port, prompt, folder):
    url = f"http://127.0.0.1:{port}/mcp"
    if agent == "claude-code":
        servers = {"mcpServers": {"rehearsal": {"type": "http", "url": url, "timeout": 300000}}}
        return [
            os.environ.get("CLAUDE", "claude"), "-p", prompt, "--model", model or "sonnet",
            "--mcp-config", json.dumps(servers), "--strict-mcp-config", "--setting-sources", "",
            "--allowedTools", "mcp__rehearsal__brief,mcp__rehearsal__rehearse,Read",
            "--output-format", "json", "--no-session-persistence",
        ]
    (folder / "opencode.json").write_text(json.dumps({"mcp": {"rehearsal": {
        "type": "remote", "url": url, "enabled": True, "timeout": 300000}}}))
    return [
        os.environ.get("OPENCODE", "opencode"), "run", "--standalone", "--auto", "--format", "json",
        "-m", model or "opencode/big-pickle", prompt,
    ]


class Server:
    """A Rehearsal server with a memory and a journal of its own."""

    def __init__(self, port, name, data):
        self.port, self.name, self.data = port, name, data
        self.env = os.environ | {"REHEARSAL_DATA": str(data), "MEKO_DATAPACK": name}

    async def __aenter__(self):
        teach = await asyncio.create_subprocess_exec("rehearsal", "learn", str(DOCUMENT),
                                                     env=self.env)
        if await teach.wait():
            sys.exit("Could not reach Meko.")
        self.process = await asyncio.create_subprocess_exec(
            "rehearsal", "serve", "--port", str(self.port), env=self.env,
            stdout=asyncio.subprocess.PIPE)
        while not (key := re.search(r"#key=(\S+)", (await self.process.stdout.readline()).decode())):
            pass
        self.key = key.group(1)
        while True:  # it prints the key a moment before it listens
            try:
                await self.journal()
                return self
            except httpx.ConnectError:
                await asyncio.sleep(0.2)

    async def __aexit__(self, *_):
        self.process.terminate()
        await self.process.wait()

    async def journal(self):
        async with httpx.AsyncClient() as http:
            return (await http.get(f"http://127.0.0.1:{self.port}/api/journal")).json()

    async def approve_all(self):
        url = f"http://127.0.0.1:{self.port}/api/notes"
        async with httpx.AsyncClient(timeout=60) as http:
            waiting = (await http.get(url)).json()["waiting"]
            for note in waiting:
                done = await http.post(f"{url}/{note['id']}/approve",
                                       headers={"x-reviewer-key": self.key})
                done.raise_for_status()
        return waiting


def tokens(agent, output):
    """Tokens the agent wrote, thinking included."""
    try:
        if agent == "claude-code":
            reply = json.loads(output)
            reply = reply[-1] if isinstance(reply, list) else reply
            return sum(m["outputTokens"] for m in reply["modelUsage"].values())
        total = 0
        for line in output.splitlines():
            if '"step_finish"' in line:
                used = json.loads(line)["part"]["tokens"]
                total += used["output"] + used["reasoning"]
        return total
    except (ValueError, KeyError):
        return None


def keep_first_draft(path):
    """The parts of a report that results.html draws."""
    report = json.loads(path.read_text())
    kept = {k: report[k] for k in ("id", "sql", "why", "limits", "change_end", "verdict")}
    kept["requests"] = [[r[0], r[1], None, bool(r[3])] for r in report["requests"]]
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / path.name).write_text(json.dumps(kept, separators=(",", ":")))


def cut_off(out):
    """The free model's limit, if the session ended on it. After a short one it may have gone on."""
    limits = list(re.finditer(rb'retryAfterMs[\\"]*:(\d+)', out))
    if limits and b'"step_finish"' not in out[limits[-1].end():]:
        return limits[-1]


async def session(server, agent, model, ticket, work, **labels):
    folder = work / labels["arm"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "schema.sql").write_text((work / "schema.sql").read_text())
    seen = len(await server.journal())
    started = time.time()
    with tempfile.TemporaryFile() as said:  # a file, so what a stopped agent said is kept too
        process = await asyncio.create_subprocess_exec(
            *command(agent, model, server.port, PROMPT.format(text=ticket["text"]), folder),
            cwd=folder, stdin=asyncio.subprocess.DEVNULL,
            stdout=said, stderr=asyncio.subprocess.PIPE)
        try:
            _, err = await asyncio.wait_for(process.communicate(), 600)
        except TimeoutError:
            process.kill()
            err = b"stopped after 10 minutes"
            await process.wait()
        said.seek(0)
        out = said.read()
    limit = cut_off(out)
    if limit:
        # The model's free allowance ran out, now or halfway. Wait for it and do this one again.
        pause = int(limit.group(1)) / 1000 + 60
        print(f"{labels['arm']:6} {ticket['id']:18} #{labels['time']} out of free use, "
              f"waiting {pause / 60:.0f} minutes", flush=True)
        await asyncio.sleep(pause)
        return await session(server, agent, model, ticket, work, **labels)
    new = (await server.journal())[seen:]
    runs = [{"id": e["run"], "passed": e["passed"], "trial": e["trial"], "reasons": e["reasons"],
             **e["customers"]}
            for e in new if e["kind"] == "run"]
    result = {
        **labels, "ticket": ticket["id"], "like": ticket.get("like"), "agent": agent,
        "model": model, "seconds": round(time.time() - started), "tokens":
        tokens(agent, out.decode(errors="replace")), "asked_first": bool(new) and new[0]["kind"]
        == "brief", "notes_shown": sorted({n for e in new if e["kind"] == "brief"
                                           for n in e["notes"]}), "runs": runs,
    }
    if runs:
        keep_first_draft(server.data / "runs" / f"{runs[0]['id']}.json")
    if not runs:
        result["problem"] = (err or out)[-300:].decode(errors="replace")
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(result) + "\n")
    drafts = " ".join(("trial:" if r["trial"] else "") + ("pass" if r["passed"] else
                      f"FAIL({r['waited']}w {r['failed']}e)") for r in runs)
    print(f"{labels['arm']:6} {ticket['id']:18} #{labels['time']} {result['seconds']:4}s  "
          f"{drafts or 'no rehearsal'}", flush=True)


def done_already():
    if not RESULTS.exists():
        return set()
    rows = [json.loads(line) for line in RESULTS.read_text(encoding="utf-8").splitlines()]
    return {(r["group"], r["arm"], r["ticket"], r["time"]) for r in rows if r["runs"]}


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["learn", "follow"])
    parser.add_argument("--agent", choices=["claude-code", "opencode"], required=True)
    parser.add_argument("--model")
    parser.add_argument("--teacher", default="claude-code", help="whose notes to follow")
    parser.add_argument("--times", type=int, default=3)
    parser.add_argument("--work", type=Path, default=Path("/tmp/shop"))
    args = parser.parse_args()

    tickets = tomllib.loads((HERE / "tickets.toml").read_text(encoding="utf-8"))[args.step]
    data = Config().data_dir / "experiments"
    done = done_already()

    if args.step == "learn":
        group = f"learn:{args.agent}"
        async with Server(PORTS["notes"], f"taught-by-{args.agent}", data / args.agent) as server:
            for ticket in tickets:
                if (group, "learn", ticket["id"], 1) not in done:
                    await session(server, args.agent, args.model, ticket, args.work,
                                  group=group, arm="learn", time=1)
            for note in await server.approve_all():
                print("\nApproved:\n" + note["text"])
        return

    group = f"{args.teacher}>{args.agent}"

    async def one_arm(arm, name):
        async with Server(PORTS[arm], name, data / f"{args.agent}-{arm}") as server:
            for time_ in range(1, args.times + 1):
                for ticket in tickets:
                    if (group, arm, ticket["id"], time_) not in done:
                        await session(server, args.agent, args.model, ticket, args.work,
                                      group=group, arm=arm, time=time_)

    await asyncio.gather(one_arm("empty", f"empty-for-{args.agent}"),
                         one_arm("notes", f"taught-by-{args.teacher}"))


if __name__ == "__main__":
    asyncio.run(main())
