"""R1 to R14 in SPEC.md, against a real Postgres."""

import asyncio

import psycopg
import pytest
from conftest import SHOP, query, small_config

from rehearsal.copies import copy, drop, fresh_copy, no_copying
from rehearsal.rehearse import rehearse

ADD = "alter table orders add column gift_note text;"
PATIENT = "set lock_timeout = '200ms';\n"


def codes(report):
    return [r["code"] for r in report["verdict"]["reasons"]]


async def test_r1_a_change_that_waits_makes_every_customer_wait(cfg):
    report = await rehearse(cfg, ADD)
    assert codes(report) == ["lock_queue"]
    assert "behind the warehouse report" in report["verdict"]["reasons"][0]["text"]
    assert report["verdict"]["customers"]["longest_wait"] > 0.5


async def test_r2_the_same_change_gets_in_without_a_queue(cfg):
    report = await rehearse(cfg, PATIENT + ADD)
    assert report["verdict"]["passed"], report["verdict"]
    assert report["statements"][1]["tries"] > 1


async def test_r3_errors_name_the_statement_and_the_detail(cfg):
    report = await rehearse(
        cfg,
        "alter table payments add constraint payments_order_fk "
        "foreign key (order_id) references orders (id);",
    )
    [reason] = report["verdict"]["reasons"]
    assert reason["code"] == "sql_error"
    assert "payments_order_fk" in reason["statement"]
    assert "is not present in table" in reason["error"]


async def test_r4_a_rename_breaks_the_running_shop_but_loses_nothing(cfg):
    report = await rehearse(cfg, PATIENT + "alter table orders rename column total to amount;")
    assert codes(report) == ["requests_failed"]


async def test_r5_a_drop_must_be_announced(cfg):
    drop = PATIENT + "alter table payments drop column paid_at;"
    assert codes(await rehearse(cfg, drop)) == ["data_lost"]
    assert (await rehearse(cfg, drop, expected_drops=["payments.paid_at"]))["verdict"]["passed"]


@pytest.mark.parametrize("sql", [PATIENT + ADD, "delete from payments;", "select 1/0;"])
async def test_r6_the_real_database_is_untouched_and_the_copy_is_gone(cfg, sql):
    look = ("select (select count(*) from orders), (select count(*) from payments), "
            "(select count(*) from information_schema.columns where table_name = 'orders')")
    before = query(cfg, look)
    await rehearse(cfg, sql)
    assert query(cfg, look) == before
    assert query(cfg, f"select from pg_database where datname like '{SHOP}_copy_%'") == []


async def test_r7_a_change_that_never_ends_is_stopped(small_shop, tmp_path):
    cfg = small_config(tmp_path, change_limit=1.5)
    report = await rehearse(cfg, "select pg_sleep(60);")
    assert "not finished after" in report["verdict"]["reasons"][0]["error"]
    assert report["change_end"] - report["change_start"] < 4


@pytest.mark.parametrize("sql", [
    "drop database SHOP;",
    "drop database SHOP_snapshot;",
    "create role intruder superuser;",
    "copy orders to program 'cat';",
    "alter system set work_mem = '1GB';",
    "set role shop_app;",
    "alter role shop_app set statement_timeout = '1ms';",
    "alter database SHOP set statement_timeout = '1ms';",
])
async def test_r8_a_change_cannot_leave_its_copy(cfg, sql):
    report = await rehearse(cfg, sql.replace("SHOP", SHOP))
    assert codes(report) == ["sql_error"]
    assert query(cfg, "select count(*) from orders", cfg.database)[0][0] == 200_000


async def test_r8_role_settings_do_not_outlive_the_copy(cfg):
    await rehearse(cfg, "alter role current_user set statement_timeout = '1ms';")
    left = query(cfg, "select rolconfig from pg_roles where rolname in "
                      f"('{cfg.pg_role}', '{cfg.practice_role}')")
    assert left == [(None,), (None,)]


async def test_r9_a_half_built_index_is_reported(cfg):
    report = await rehearse(
        cfg, "create unique index concurrently customers_email_key on customers (lower(email));"
    )
    assert codes(report) == ["sql_error", "broken_index"]


async def test_r10_an_unfinished_transaction_fails(cfg):
    report = await rehearse(cfg, "begin;\n" + PATIENT + "create table wishes (id int);")
    assert "never committed" in report["verdict"]["reasons"][0]["error"]


async def test_r11_customers_do_not_hide_deleted_rows(cfg):
    assert "data_lost" in codes(await rehearse(cfg, "delete from payments where id <= 3;"))


async def test_r12_no_sql_is_not_a_pass(cfg):
    assert codes(await rehearse(cfg, "-- nothing yet")) == ["sql_error"]


async def test_a_renamed_table_is_not_lost(cfg):
    assert "data_lost" not in codes(
        await rehearse(cfg, "alter table products rename to catalog;"))


async def test_r8_the_practice_role_has_no_rights_of_the_shop_role(cfg):
    async with await psycopg.AsyncConnection.connect(cfg.dsn(cfg.database, cfg.pg_role)) as shop:
        report = await rehearse(
            cfg, "select pg_terminate_backend(pid) from pg_stat_activity "
                 f"where pid = {shop.info.backend_pid};")
        assert codes(report) == ["sql_error"]
        await shop.execute("select 1")


async def test_a_copy_left_by_a_killed_run_is_cleaned_up(cfg):
    left = f"{cfg.database}_copy_left"
    await copy(cfg, cfg.snapshot, left)
    async with fresh_copy(cfg):
        pass
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres")) as conn:
        found = await conn.execute("select from pg_database where datname = %s", (left,))
        assert await found.fetchone() is None


async def test_r13_a_planted_operator_does_not_run_as_admin(cfg):
    planted = """
create function same_schema(oid, regnamespace) returns boolean language plpgsql as $$
begin
    if (select rolsuper from pg_roles where rolname = current_user) then
        raise exception 'ran as admin';
    end if;
    return $1 = $2::oid;
end $$;
create operator public.= (leftarg = oid, rightarg = regnamespace, function = same_schema);
"""
    assert "sql_error" not in codes(await rehearse(cfg, planted))


async def test_r14_copying_waits_until_nobody_is_timed(cfg):
    other = f"{cfg.database}_other"
    async with no_copying(cfg):
        copying = asyncio.create_task(copy(cfg, cfg.snapshot, other))
        await asyncio.sleep(1)
        assert not copying.done()
    await copying
    await drop(cfg, other)
