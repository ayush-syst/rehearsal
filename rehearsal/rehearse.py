"""One rehearsal: copy the database, open the shop, make the change, see what happens."""

import asyncio
import hashlib
import json
import uuid
from datetime import UTC, datetime

import psycopg

from . import sql as sqltext
from .copies import fresh_copy, no_copying, turn
from .traffic import Customers, stopwatch, warehouse_report
from .verdict import judge
from .watch import Watcher

LOCK_TIMEOUT = "55P03"

FACTS = """
select (select max(id) from public.orders), (select max(id) from public.customers)
"""
# Tables and columns are followed by number, so a rename is not mistaken for a drop.
COLUMNS = """
select c.oid::int8, c.relname, a.attnum, a.attname
from pg_attribute a join pg_class c on c.oid = a.attrelid
where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p')
  and a.attnum > 0 and not a.attisdropped
"""
BROKEN_INDEXES = """
select index.relname, tab.relname
from pg_index i join pg_class index on index.oid = i.indexrelid
join pg_class tab on tab.oid = i.indrelid
where not i.indisvalid and i.indislive
"""


def sql_hash(script):
    return hashlib.sha256(script.strip().encode()).hexdigest()


def error_text(e):
    detail = f" ({e.diag.message_detail})" if e.diag.message_detail else ""
    return f"{e.sqlstate}: {str(e).splitlines()[0]}{detail}"


async def _fetch(dsn, query, args=None):
    async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as conn:
        return await (await conn.execute(query, args)).fetchall()


async def _count_rows(dsn, tables):
    counts = {}
    async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as conn:
        for table in sorted(tables):
            query = psycopg.sql.SQL("select count(*) from {}").format(
                psycopg.sql.Identifier("public", table))
            counts[table] = (await (await conn.execute(query)).fetchone())[0]
    return counts


async def apply_change(dsn, script, clock, limit):
    """Run the script the way a migration tool would: one statement at a time, trying again
    when a statement gives up because of its own lock_timeout."""
    log = []
    conn = await psycopg.AsyncConnection.connect(dsn, autocommit=True)
    pid = conn.info.backend_pid
    deadline = clock() + limit

    async def run():
        units = sqltext.units(sqltext.split(script))
        if not units:
            log.append({"sql": script, "start": clock(), "end": clock(), "tries": 0,
                        "error": "there is no SQL statement in the script"})
        for unit in units:
            entry = {"sql": "\n".join(f"{s};" for s in unit), "start": clock(), "tries": 0}
            log.append(entry)
            while True:
                entry["tries"] += 1
                try:
                    for statement in unit:
                        await conn.execute(statement)
                    entry["end"] = clock()
                    break
                except psycopg.Error as e:
                    if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                        await conn.rollback()
                    if e.sqlstate == LOCK_TIMEOUT and clock() < deadline:
                        await asyncio.sleep(0.4)
                        continue
                    entry["end"] = clock()
                    entry["error"] = error_text(e)
                    return
        if units and conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
            log[-1]["error"] = "the script opened a transaction and never committed it"

    try:
        await asyncio.wait_for(run(), limit)
    except TimeoutError:
        async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as other:
            await other.execute("select pg_terminate_backend(%s)", (pid,))
        log[-1]["end"] = clock()
        log[-1]["error"] = f"stopped: not finished after {limit:.0f} seconds"
    finally:
        await conn.close()
    return log


async def rehearse(cfg, script, task="", agent="", expected_drops=(), on_start=None):
    run_id = uuid.uuid4().hex[:10]
    report = {
        "id": run_id,
        "task": task,
        "agent": agent,
        "sql": script,
        "sql_hash": sql_hash(script),
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "limits": {"longest_ok_wait": cfg.longest_ok_wait, "rate": cfg.requests_per_second},
    }
    async with turn(cfg), fresh_copy(cfg) as name:
        as_change = cfg.dsn(name, cfg.practice_role, "change")
        # The checks run as admin, because a change may alter the settings of its own role.
        as_admin = cfg.careful_dsn(name)
        [(orders, customers)] = await _fetch(as_admin, FACTS)
        before = await _fetch(as_admin, COLUMNS)
        rows_before = await _count_rows(as_admin, {t for _, t, _, _ in before})

        clock = stopwatch()
        watcher = Watcher(cfg.careful_dsn(name, "watcher"), clock)
        people = Customers(
            cfg.dsn(name, cfg.practice_role, "customer"),
            cfg.requests_per_second, cfg.connections, clock, orders, customers,
        )
        async with no_copying(cfg), people:
            if on_start:
                on_start(report, people, clock)
            watching = asyncio.create_task(watcher.run())
            shopping = asyncio.create_task(people.shop())
            await asyncio.sleep(cfg.warm_up / 2)
            report["warehouse_report"] = [round(clock(), 2), None]
            reporting = asyncio.create_task(
                warehouse_report(cfg.dsn(name, cfg.practice_role, "report"), cfg.report_seconds)
            )
            await asyncio.sleep(cfg.warm_up / 2)
            reporting.add_done_callback(
                lambda _: report["warehouse_report"].__setitem__(1, round(clock(), 2)))
            report["change_start"] = round(clock(), 3)
            log = await apply_change(as_change, script, clock, cfg.change_limit)
            report["change_end"] = round(clock(), 3)
            await asyncio.sleep(cfg.cool_down)
            people.stop()
            await shopping
            watcher.stop()
            await watching
            reporting.cancel()
            await asyncio.gather(reporting, return_exceptions=True)

        after = await _fetch(as_admin, COLUMNS)
        rows_after = await _count_rows(as_admin, {t for _, t, _, _ in after})
        report["broken_indexes"] = [
            {"index": i, "table": t} for i, t in await _fetch(as_admin, BROKEN_INDEXES)
        ]

    report["statements"] = [
        {**s, "start": round(s["start"], 3), "end": round(s["end"], 3)} for s in log
    ]
    report["watch"] = watcher.summary()
    report["requests"] = [
        [round(r.at, 3), None if r.took is None else round(r.took, 4), r.kind, r.error]
        for r in people.requests
    ]
    # Rows the customers added count too, or they would hide rows the change deleted.
    # A table may also be swapped for a new one with the same name.
    name_now = {oid: t for oid, t, _, _ in after}
    report["rows"] = {
        t: [rows_before[t] + people.added.get(t, 0),
            max((rows_after[now] for now in {name_now.get(oid), t} if now in rows_after),
                default=None)]
        for oid, t in {(oid, t) for oid, t, _, _ in before}
    }
    kept = {(oid, n) for oid, _, n, _ in after} | {(t, c) for _, t, _, c in after}
    report["dropped_columns"] = sorted(
        f"{t}.{c}" for oid, t, n, c in before if (oid, n) not in kept and (t, c) not in kept)
    report["verdict"] = judge(report, cfg.longest_ok_wait, set(expected_drops))
    return report


def report_bytes(report):
    return json.dumps(report, separators=(",", ":"), sort_keys=True).encode()
