"""Copies of the database. Each run gets its own and throws it away."""

import uuid
from contextlib import asynccontextmanager

import psycopg
from psycopg import sql

# Copying or dropping a database makes Postgres write everything to disk. That slows down every
# database on the server, so it has to wait until nobody is being timed.
TIMING = "rehearsal timing"


async def _admin(cfg, statement):
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres"), autocommit=True) as conn:
        await conn.execute(statement)


async def _heavy(cfg, statement):
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres"), autocommit=True) as conn:
        await conn.execute("select pg_advisory_lock(hashtext(%s))", (TIMING,))
        await conn.execute(statement)


@asynccontextmanager
async def no_copying(cfg):
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres"), autocommit=True) as conn:
        await conn.execute("select pg_advisory_lock_shared(hashtext(%s))", (TIMING,))
        yield


async def drop(cfg, name):
    await _heavy(cfg, sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(name)))


async def copy(cfg, source, name):
    await _heavy(
        cfg,
        sql.SQL("create database {} template {} strategy file_copy").format(
            sql.Identifier(name), sql.Identifier(source)
        ),
    )


async def take_snapshot(cfg):
    """Copy the real database once. Rehearsals copy the snapshot, so the original is left alone."""
    await drop(cfg, cfg.snapshot)
    await copy(cfg, cfg.database, cfg.snapshot)


@asynccontextmanager
async def turn(cfg):
    """Wait for our turn. Two runs at once would slow each other down and spoil the timings,
    and Postgres cannot copy a snapshot while something else is connected to it."""
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres"), autocommit=True) as conn:
        await conn.execute("select pg_advisory_lock(hashtext(%s))", (cfg.snapshot,))
        yield


async def _hand_over(cfg, name):
    """Make the practice role the owner of everything in this copy. It gets no rights of the
    shop's own role, which could for example end the real shop's sessions."""
    shop, role = sql.Identifier(cfg.pg_role), sql.Identifier(cfg.practice_role)
    async with await psycopg.AsyncConnection.connect(cfg.dsn(name), autocommit=True) as conn:
        found = await conn.execute("select from pg_roles where rolname = %s", (cfg.practice_role,))
        if await found.fetchone() is None:
            await conn.execute(sql.SQL("create role {} login").format(role))
        member = await conn.execute(
            "select from pg_auth_members where member = %s::regrole and roleid = %s::regrole",
            (f'"{cfg.practice_role}"', f'"{cfg.pg_role}"'))
        if await member.fetchone() is not None:
            await conn.execute(sql.SQL("revoke {} from {}").format(shop, role))
        await conn.execute(sql.SQL("reassign owned by {} to {}").format(shop, role))
        await conn.execute(sql.SQL("grant create on schema public to {}").format(role))


async def _drop_leftovers(cfg, prefix):
    """Copies from runs that were killed. Only call this in our turn."""
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres"), autocommit=True) as conn:
        found = await conn.execute(
            "select datname from pg_database where starts_with(datname, %s)", (prefix,))
        for (name,) in await found.fetchall():
            await drop(cfg, name)


@asynccontextmanager
async def fresh_copy(cfg):
    prefix = f"{cfg.database}_copy_"
    await _drop_leftovers(cfg, prefix)
    name = prefix + uuid.uuid4().hex[:8]
    try:
        await copy(cfg, cfg.snapshot, name)
        await _hand_over(cfg, name)
        yield name
    finally:
        await drop(cfg, name)
        # A role may change its own settings, and those outlive the copy.
        await _admin(
            cfg, sql.SQL("alter role {} reset all").format(sql.Identifier(cfg.practice_role)))
