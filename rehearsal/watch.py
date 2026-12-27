"""Looks at the database twenty times a second and writes down who is waiting for whom."""

import asyncio

import psycopg

WAITING = """
select a.application_name,
       coalesce(array_agg(distinct b.application_name) filter (where b.pid is not null), '{}'),
       count(distinct a.pid)
from pg_stat_activity a
cross join lateral unnest(pg_blocking_pids(a.pid)) as blocker(pid)
left join pg_stat_activity b on b.pid = blocker.pid
where a.datname = current_database() and a.wait_event_type = 'Lock'
group by a.application_name
"""

HELD = """
select c.relname, l.mode, l.granted
from pg_locks l
join pg_stat_activity a on a.pid = l.pid and a.application_name = 'change'
join pg_class c on c.oid = l.relation and c.relkind in ('r', 'p')
join pg_namespace n on n.oid = c.relnamespace and n.nspname not in ('pg_catalog', 'pg_toast')
where l.database = (select oid from pg_database where datname = current_database())
  and l.mode in ('ShareLock', 'ShareRowExclusiveLock', 'ExclusiveLock', 'AccessExclusiveLock')
"""


class Watcher:
    def __init__(self, dsn, clock, every=0.05):
        self.dsn, self.clock, self.every = dsn, clock, every
        self.samples = []
        self.stopping = False

    async def run(self):
        async with await psycopg.AsyncConnection.connect(self.dsn, autocommit=True) as conn:
            while not self.stopping:
                at = self.clock()
                waiting = await (await conn.execute(WAITING)).fetchall()
                held = await (await conn.execute(HELD)).fetchall()
                if waiting or held:
                    self.samples.append((at, waiting, held))
                await asyncio.sleep(max(0, self.every - (self.clock() - at)))

    def stop(self):
        self.stopping = True

    def summary(self):
        """Seconds the change queued behind the report, seconds it blocked customers itself,
        the most customers stuck at once, the locks it took, and when it was in the queue."""
        queued = blocking = 0.0
        in_line = []
        most_stuck, locks = 0, {}
        for i, (at, waiting, held) in enumerate(self.samples):
            nxt = self.samples[i + 1][0] if i + 1 < len(self.samples) else at + self.every
            span = min(nxt - at, self.every * 4)
            change_queues = any(who == "change" for who, _, _ in waiting)
            stuck = sum(n for who, _, n in waiting if who == "customer")
            most_stuck = max(most_stuck, stuck)
            if change_queues:
                queued += span
                if in_line and at - in_line[-1][1] < self.every * 2:
                    in_line[-1][1] = round(at + span, 2)
                else:
                    in_line.append([round(at, 2), round(at + span, 2)])
            elif stuck:
                blocking += span
            for table, mode, granted in held:
                if granted:
                    locks.setdefault(table, {}).setdefault(mode, 0.0)
                    locks[table][mode] += span
        return {
            "change_queued": round(queued, 2),
            "change_blocked_customers": round(blocking, 2),
            "most_customers_stuck": most_stuck,
            "in_line": in_line,
            "locks": {t: {m: round(s, 2) for m, s in ms.items()} for t, ms in locks.items()},
        }
