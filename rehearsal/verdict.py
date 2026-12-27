"""Decide whether a run was safe, and say why in words a person can follow."""

from collections import Counter

LOCK_WORDS = {
    "AccessExclusiveLock": "nobody could read or write it",
    "ExclusiveLock": "nobody could write to it",
    "ShareRowExclusiveLock": "nobody could write to it",
    "ShareLock": "nobody could write to it",
}


def customer_numbers(report, ok_wait):
    took = [r[1] for r in report["requests"] if r[1] is not None]
    usual = sorted(r[1] for r in report["requests"] if r[1] is not None and r[0] < 1.0)
    return {
        "requests": len(report["requests"]),
        "waited": sum(t > ok_wait for t in took) + sum(r[1] is None for r in report["requests"]),
        "longest_wait": round(max(took, default=0.0), 2),
        "usual_wait": round(usual[len(usual) // 2], 4) if usual else None,
        "failed": sum(r[3] is not None for r in report["requests"]),
    }


def judge(report, ok_wait, expected_drops=frozenset()):
    seen = customer_numbers(report, ok_wait)
    watch = report["watch"]
    reasons = []

    def fail(code, text, **facts):
        reasons.append({"code": code, "text": text, **facts})

    for s in report["statements"]:
        if s.get("error"):
            fail("sql_error", f"The change stopped with an error: {s['error']}",
                 statement=s["sql"], error=s["error"])

    if seen["waited"]:
        people = f"{seen['waited']} of {seen['requests']} customer requests waited more than " \
                 f"{ok_wait:g} s, the longest {seen['longest_wait']:g} s."
        if not watch["change_queued"] and not watch["change_blocked_customers"]:
            fail("slow", f"The database was too busy with the change to answer in time. {people}",
                 **seen)
        elif watch["change_queued"] >= watch["change_blocked_customers"]:
            fail("lock_queue",
                 f"The change stood in line behind the warehouse report for "
                 f"{watch['change_queued']:g} s, and every customer had to stand behind it. {people}",
                 seconds=watch["change_queued"], **seen)
        else:
            table, mode = _worst_lock(watch["locks"])
            how = f"It locked {table}, so {LOCK_WORDS[mode]}" if table else \
                "It held on to rows that customers needed"
            fail("table_locked" if table else "rows_locked",
                 f"{how} for {watch['change_blocked_customers']:g} s. {people}",
                 seconds=watch["change_blocked_customers"], table=table, lock=mode, **seen)

    errors = Counter(r[3] for r in report["requests"] if r[3])
    if errors:
        message, count = errors.most_common(1)[0]
        fail("requests_failed",
             f"{seen['failed']} customer requests failed. The most common error: {message}",
             count=seen["failed"], error=message, times=count)

    for table, (before, after) in report["rows"].items():
        if table in expected_drops:
            continue
        if after is None:
            fail("data_lost", f"Table {table} is gone, with its {before:,} rows.", table=table)
        elif after < before:
            fail("data_lost", f"{before - after:,} rows disappeared from {table}.", table=table)
    for column in report["dropped_columns"]:
        table = column.split(".")[0]
        if column not in expected_drops and report["rows"][table][1] is not None:
            fail("data_lost", f"Column {column} is gone, with everything in it.", column=column)

    for broken in report["broken_indexes"]:
        fail("broken_index",
             f"Index {broken['index']} on {broken['table']} was left half built. Postgres keeps "
             f"updating it but never uses it.", **broken)

    return {"passed": not reasons, "reasons": reasons, "customers": seen}


def _worst_lock(locks):
    held = [(seconds, table, mode) for table, modes in locks.items()
            for mode, seconds in modes.items()]
    if not held:
        return None, None
    _, table, mode = max(held)
    return table, mode
