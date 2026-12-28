"""What agents and the reviewer can do. The MCP tools and the web page both go through here."""

import json
import secrets
import uuid
from datetime import UTC, datetime

from .copies import take_snapshot, turn
from .meko import MekoError
from .notes import write_note
from .rehearse import apply_change, rehearse, report_bytes, sql_hash
from .traffic import stopwatch

NEXT = {
    (True, False): "Done. Hand over this exact SQL.",
    (True, True): "This was a trial, so it does not count. Rehearse the whole change with trial "
                  "set to false, also if this already was the whole change.",
    (False, False): "Change the SQL and rehearse it again.",
    (False, True): "Change the SQL and rehearse it again.",
}


class NotAllowed(Exception):
    pass


class Service:
    def __init__(self, cfg, memory, run=rehearse):
        self.cfg, self.memory, self.run = cfg, memory, run
        self.reviewer_key = secrets.token_urlsafe(16)
        self.live = None
        (cfg.data_dir / "runs").mkdir(parents=True, exist_ok=True)
        self.journal_file = cfg.data_dir / "journal.jsonl"

    def journal(self):
        if not self.journal_file.exists():
            return []
        lines = self.journal_file.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def _write(self, kind, **entry):
        entry = {"kind": kind, "at": datetime.now(UTC).isoformat(timespec="seconds"), **entry}
        with self.journal_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def report(self, run_id):
        return json.loads((self.cfg.data_dir / "runs" / f"{run_id}.json").read_bytes())

    async def brief(self, agent, task, tables=(), kind=""):
        tables = list(tables)
        notes, passages, memory = [], [], "on"
        change, trace = uuid.uuid4().hex, None
        try:
            change = await self.memory.start_change(agent, task)
            trace = self.memory.trace_url(change)
            # Two questions, because a search for "rename customers.full_name" finds what is known
            # about customers and misses what happened when somebody renamed a column elsewhere.
            questions = [f"{task}. Tables: {', '.join(tables)}" if tables else task]
            if kind:
                questions.append(kind)
            for question in questions:
                more, texts = await self.memory.look_up(agent, change, question)
                notes += [n for n in more if n not in notes]
                passages += [t for t in texts if t not in passages]
        except MekoError:
            memory = "off"
        self._write("brief", change=change, agent=agent, task=task, tables=tables,
                    notes=[n["id"] for n in notes], trace=trace,
                    told=[f"a note by {n['by']} ({n['text'].partition(chr(10))[0]})" for n in notes])
        return {"change": change, "notes": notes, "documents": passages, "memory": memory}

    async def rehearse(self, agent, change, sql, why="", drops=(), trial=False):
        mine = [e for e in self.journal() if e.get("change") == change]
        start = next((e for e in mine if e["kind"] == "brief"), None)
        if not start:
            raise NotAllowed(f"There is no change {change!r}. Call `brief` first, and pass the "
                             "change id it returns.")
        schema = self._schema()

        def show(report, people, clock):
            nonlocal schema
            schema = self._schema()  # it is our turn now, so no release can come in between
            self.live = (report | {"change": change, "why": why, "trial": trial}, report, people, clock)

        try:
            report = await self.run(self.cfg, sql, task=start["task"], agent=agent,
                                    expected_drops=drops, on_start=show)
        finally:
            self.live = None
        report |= {"change": change, "why": why, "trial": trial}
        body = report_bytes(report)
        (self.cfg.data_dir / "runs" / f"{report['id']}.json").write_bytes(body)

        verdict = report["verdict"]
        reasons = [r["text"] for r in verdict["reasons"]]
        runs = [e for e in mine if e["kind"] == "run"]
        failed = [e["run"] for e in runs if not e["passed"]]
        note = None
        if verdict["passed"] and not trial and failed and not any(e["note"] for e in runs):
            note = write_note(start["task"], start["tables"],
                              [self.report(r) for r in failed], report)
        outcome = "Passed." if verdict["passed"] else "Failed. " + " ".join(reasons)
        if start.get("told"):  # a journal from before this was kept has none
            outcome += f"\n\nIt had been given {', and '.join(start['told'])}."
        artifact, saved = None, True
        try:
            artifact = await self.memory.save_draft(agent, change, report, body, outcome)
            if note:
                await self.memory.save_note(
                    agent, change, note,
                    {"tables": start["tables"], "passed_run": report["id"], "failed_runs": failed})
        except MekoError:
            saved, note = False, None

        self._write("run", change=change, run=report["id"], agent=agent, task=start["task"],
                    sql_hash=report["sql_hash"], schema=schema, passed=verdict["passed"],
                    trial=trial, reasons=reasons,
                    customers=verdict["customers"], note=bool(note))
        return {"run": report["id"], "passed": verdict["passed"], "reasons": reasons,
                "customers": verdict["customers"], "saved": saved, "artifact": artifact,
                "note": note, "next": NEXT[verdict["passed"], trial]}

    async def release(self, sql):
        async with turn(self.cfg):
            passed = self._check_rehearsed(sql_hash(sql))
            log = await self._apply(self.cfg.database, sql)
            error = next((s["error"] for s in log if s.get("error")), None)
            self._write("release", change=passed["change"], agent=passed["agent"],
                        sql_hash=sql_hash(sql), released=error is None, error=error)
            if error:
                raise NotAllowed(f"The real database refused it: {error}. "
                                 "Run `rehearsal snapshot` before the next rehearsal.")
            log = await self._apply(self.cfg.snapshot, sql)
            if any(s.get("error") for s in log):
                await take_snapshot(self.cfg)

    async def snapshot(self):
        """Copy the real database again. What passed on the old copy no longer counts."""
        async with turn(self.cfg):
            await take_snapshot(self.cfg)
            self._write("snapshot")

    def _schema(self):
        """Goes up each time the snapshot changes."""
        return sum(e["kind"] in ("release", "snapshot") for e in self.journal())

    def _check_rehearsed(self, wanted):
        for entry in reversed(self.journal()):
            if entry["kind"] == "run" and entry["sql_hash"] == wanted:
                if entry["passed"] and entry["trial"]:
                    continue
                if not entry["passed"]:
                    raise NotAllowed("This SQL did not pass its last rehearsal.")
                if entry.get("schema") != self._schema():
                    raise NotAllowed("The database has changed since this SQL was rehearsed. "
                                     "Rehearse it again.")
                return entry
        raise NotAllowed("This exact SQL has not been rehearsed.")

    def check(self, sql):
        """For a git hook: fine if this SQL was released already, or passed and still counts."""
        wanted = sql_hash(sql)
        if not any(e["kind"] == "release" and e["released"] and e["sql_hash"] == wanted
                   for e in self.journal()):
            self._check_rehearsed(wanted)

    async def _apply(self, database, sql):
        dsn = self.cfg.dsn(database, self.cfg.pg_role, "change")
        return await apply_change(dsn, sql, stopwatch(), self.cfg.change_limit)

    def _check_key(self, key):
        if not secrets.compare_digest((key or "").encode(), self.reviewer_key.encode()):
            raise NotAllowed("Only the reviewer can do that.")

    async def waiting(self):
        return await self.memory.waiting()

    async def approved(self):
        return await self.memory.approved()

    async def approve(self, note_id, key):
        self._check_key(key)
        await self.memory.approve(note_id)

    async def reject(self, note_id, key):
        self._check_key(key)
        await self.memory.reject(note_id)
