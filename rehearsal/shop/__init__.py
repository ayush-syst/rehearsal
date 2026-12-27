"""Corner Shop, the demo database."""

import re
from pathlib import Path

import psycopg
from psycopg import sql

from ..copies import drop, take_snapshot
from ..sql import split

HERE = Path(__file__).parent
MARK = "Corner Shop demo"


async def open_shop(cfg, orders=4_000_000):
    """Build the shop from nothing and take the first snapshot."""
    name, role = sql.Identifier(cfg.database), sql.Identifier(cfg.pg_role)
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres"), autocommit=True) as conn:
        found = await conn.execute(
            "select shobj_description(oid, 'pg_database') from pg_database where datname = %s",
            (cfg.database,),
        )
        row = await found.fetchone()
        if row and row[0] != MARK:
            raise SystemExit(
                f"There is already a database called {cfg.database} and it is not the demo shop. "
                "Nothing was changed."
            )
        roles = await conn.execute("select 1 from pg_roles where rolname = %s", (cfg.pg_role,))
        if not await roles.fetchone():
            await conn.execute(sql.SQL("create role {} login").format(role))
        await drop(cfg, cfg.snapshot)
        await drop(cfg, cfg.database)
        # The shop's role owns the tables but not the database, so it cannot drop it.
        await conn.execute(sql.SQL("create database {}").format(name))
        await conn.execute(
            sql.SQL("comment on database {} is {}").format(name, sql.Literal(MARK)))

    async with await psycopg.AsyncConnection.connect(cfg.dsn(cfg.database), autocommit=True) as conn:
        await conn.execute(sql.SQL("grant create on schema public to {}").format(role))
    async with await psycopg.AsyncConnection.connect(
        cfg.dsn(cfg.database, cfg.pg_role), autocommit=True
    ) as conn:
        for file in ("schema.sql", "seed.sql"):
            script = (HERE / file).read_text(encoding="utf-8")
            for statement in split(re.sub(r"(?<!:):orders\b", str(int(orders)), script)):
                await conn.execute(statement)
    await take_snapshot(cfg)
