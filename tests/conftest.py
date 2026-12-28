import asyncio
import os
import uuid

import psycopg
import pytest

from rehearsal.config import Config
from rehearsal.copies import take_snapshot
from rehearsal.meko import Meko, MekoError
from rehearsal.shop import open_shop

# Each test worker has its own shop.
SHOP = "shop_test_" + os.environ.get("PYTEST_XDIST_WORKER", "gw0")


def small_config(tmp_path, **changes):
    defaults = {
        "database": SHOP, "snapshot": f"{SHOP}_snapshot", "data_dir": tmp_path,
        "warm_up": 0.6, "cool_down": 0.4, "report_seconds": 1.6, "longest_ok_wait": 0.5,
        "connections": 15,  # four workers must fit in the 100 that Postgres allows by default
    }
    return Config(**(defaults | changes))


@pytest.fixture(scope="session")
def small_shop(tmp_path_factory):
    cfg = small_config(tmp_path_factory.mktemp("shop"))
    try:
        psycopg.connect(cfg.dsn("postgres")).close()
    except psycopg.OperationalError:
        pytest.skip("Postgres is not running")
    asyncio.run(open_shop(cfg, orders=200_000))


@pytest.fixture
def cfg(small_shop, tmp_path):
    return small_config(tmp_path)


@pytest.fixture
async def fresh_shop(cfg):
    """For tests that release changes: a real database of their own."""
    from rehearsal.copies import copy, drop
    name = f"{SHOP}_{uuid.uuid4().hex[:6]}"
    own = small_config(cfg.data_dir, database=name, snapshot=f"{name}_snapshot")
    await copy(cfg, cfg.snapshot, name)
    await take_snapshot(own)
    yield own
    await drop(own, own.snapshot)
    await drop(own, own.database)
    query(cfg, f"drop role if exists {own.practice_role}")


@pytest.fixture
async def meko():
    memory = Meko.from_env(datapack=f"rehearsal-tests-{uuid.uuid4().hex[:8]}")
    try:
        await memory.open()
    except MekoError:
        pytest.skip("Meko is not running")
    yield memory
    await memory.call("datapack_delete", conversation_id=await memory._reviews())


def query(cfg, sql, database=None):
    with psycopg.connect(cfg.dsn(database or cfg.database), autocommit=True) as conn:
        found = conn.execute(sql)
        return found.fetchall() if found.description else []
