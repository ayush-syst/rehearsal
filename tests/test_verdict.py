import pytest

from rehearsal.verdict import judge


def report(**changes):
    base = {
        "requests": [[0.1 * i, 0.002, "look up order", None] for i in range(100)],
        "statements": [{"sql": "select 1;", "start": 2, "end": 2.1, "tries": 1}],
        "watch": {"change_queued": 0, "change_blocked_customers": 0,
                  "most_customers_stuck": 0, "locks": {}},
        "rows": {"orders": [10, 12]},
        "dropped_columns": [],
        "broken_indexes": [],
    }
    return base | changes


def codes(r, **kw):
    return [x["code"] for x in judge(r, 1.0, **kw)["reasons"]]


def test_a_quiet_run_passes():
    assert judge(report(), 1.0)["passed"]


def test_waiting_behind_the_report_is_told_apart_from_locking_the_table():
    slow = [[3, 5.0, "checkout", None]]
    queue = {"change_queued": 5, "change_blocked_customers": 0.1, "most_customers_stuck": 9,
             "locks": {"orders": {"AccessExclusiveLock": 0.1}}}
    held = {**queue, "change_queued": 0.2, "change_blocked_customers": 5,
            "locks": {"orders": {"AccessExclusiveLock": 5}}}
    assert codes(report(requests=slow, watch=queue)) == ["lock_queue"]
    assert codes(report(requests=slow, watch=held)) == ["table_locked"]


def test_slowness_without_a_lock_is_not_blamed_on_the_report():
    assert codes(report(requests=[[3, 5.0, "checkout", None]])) == ["slow"]


def test_failed_requests_fail_the_run():
    assert codes(report(requests=[[3, 0.01, "checkout", "42703: no such column"]])) == [
        "requests_failed"
    ]


def test_a_request_that_never_came_back_counts_as_waiting():
    assert judge(report(requests=[[3, None, "checkout", None]]), 1.0)["customers"]["waited"] == 1


@pytest.mark.parametrize("allowed,expected", [(set(), ["data_lost"]), ({"orders.note"}, [])])
def test_dropping_a_column_must_be_announced(allowed, expected):
    assert codes(report(dropped_columns=["orders.note"]), expected_drops=allowed) == expected


def test_missing_rows_and_broken_indexes():
    r = report(rows={"orders": [10, 4]}, broken_indexes=[{"index": "i", "table": "orders"}])
    assert codes(r) == ["data_lost", "broken_index"]
