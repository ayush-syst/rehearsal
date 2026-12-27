"""L1 to L6 in SPEC.md."""

import pytest
from conftest import query

from rehearsal.meko import Meko
from rehearsal.service import NotAllowed, Service

GOOD = "set lock_timeout = '200ms';\nalter table orders add column gift_note text;"
OTHER = "set lock_timeout = '200ms';\nalter table orders add column gift_wrap boolean;"
BAD = "alter table orders rename column total to amount;"


@pytest.fixture
def service(fresh_shop):
    return Service(fresh_shop, Meko("http://127.0.0.1:9", ""))


def columns(cfg):
    return {c for (c,) in query(cfg, "select column_name from information_schema.columns "
                                     "where table_name = 'orders'")}


async def test_l1_to_l4_only_the_sql_that_passed_is_released(service):
    with pytest.raises(NotAllowed, match="not been rehearsed"):
        await service.release("a", "c", GOOD)

    assert not (await service.rehearse("a", "c", BAD, ""))["passed"]
    with pytest.raises(NotAllowed, match="did not pass"):
        await service.release("a", "c", BAD)

    assert (await service.rehearse("a", "c", GOOD, ""))["passed"]
    with pytest.raises(NotAllowed, match="not been rehearsed"):
        await service.release("a", "c", GOOD.replace("gift_note", "gift_nota"))
    assert "gift_note" not in columns(service.cfg)

    assert (await service.release("a", "c", GOOD))["released"]
    assert "gift_note" in columns(service.cfg)


async def test_l5_and_l6_a_release_changes_what_later_changes_run_on(service):
    await service.rehearse("a", "c1", GOOD, "")
    await service.rehearse("b", "c2", OTHER, "")
    await service.release("a", "c1", GOOD)
    with pytest.raises(NotAllowed, match="changed since"):
        await service.release("b", "c2", OTHER)

    again = await service.rehearse("a", "c3", GOOD, "")
    assert "already exists" in again["reasons"][0]
    assert (await service.rehearse("b", "c2", OTHER, ""))["passed"]
    assert (await service.release("b", "c2", OTHER))["released"]
