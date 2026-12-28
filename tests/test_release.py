"""The L and G lines in SPEC.md."""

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


async def start(service, agent):
    return (await service.brief(agent, "Something for the shop", ["orders"]))["change"]


def columns(cfg):
    return {c for (c,) in query(cfg, "select column_name from information_schema.columns "
                                     "where table_name = 'orders'")}


async def test_l1_to_l4_only_the_sql_that_passed_is_released(service):
    with pytest.raises(NotAllowed, match="not been rehearsed"):
        await service.release(GOOD)

    change = await start(service, "a")
    assert not (await service.rehearse("a", change, BAD, ""))["passed"]
    with pytest.raises(NotAllowed, match="did not pass"):
        await service.release(BAD)

    assert (await service.rehearse("a", change, GOOD, ""))["passed"]
    with pytest.raises(NotAllowed, match="not been rehearsed"):
        await service.release(GOOD.replace("gift_note", "gift_nota"))
    assert "gift_note" not in columns(service.cfg)

    await service.release(GOOD)
    assert "gift_note" in columns(service.cfg)


async def test_g1_a_git_hook_can_ask_whether_a_file_may_be_merged(service, tmp_path):
    from rehearsal.cli import check_files
    good, bad, unknown = (tmp_path / n for n in ("good.sql", "bad.sql", "unknown.sql"))
    for file, sql in ((good, GOOD), (bad, BAD), (unknown, OTHER)):
        file.write_text(sql + "\n")
    change = await start(service, "a")
    await service.rehearse("a", change, GOOD, "")
    await service.rehearse("a", change, BAD, "")
    assert check_files(service, [good]) == 0
    assert check_files(service, [good, bad]) == 1
    assert check_files(service, [unknown]) == 1
    await service.release(GOOD)
    assert check_files(service, [good]) == 0


async def test_l5_and_l6_a_release_changes_what_later_changes_run_on(service):
    first, second = await start(service, "a"), await start(service, "b")
    await service.rehearse("a", first, GOOD, "")
    await service.rehearse("b", second, OTHER, "")
    await service.release(GOOD)
    with pytest.raises(NotAllowed, match="changed since"):
        await service.release(OTHER)

    again = await service.rehearse("a", first, GOOD, "")
    assert "already exists" in again["reasons"][0]
    assert (await service.rehearse("b", second, OTHER, ""))["passed"]
    await service.release(OTHER)
    assert {"gift_note", "gift_wrap"} <= columns(service.cfg)
