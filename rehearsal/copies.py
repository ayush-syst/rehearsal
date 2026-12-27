"""Copies of the database. Each run gets its own and throws it away."""

import uuid
from contextlib import asynccontextmanager

import psycopg
from psycopg import sql


async def _admin(cfg, statement):
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres"), autocommit=True) as conn:
        await conn.execute(statement)


async def drop(cfg, name):
    await _admin(cfg, sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(name)))


async def copy(cfg, source, name):
    await _admin(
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


async def _make_practice_role(cfg):
    async with await psycopg.AsyncConnection.connect(cfg.dsn("postgres"), autocommit=True) as conn:
        found = await conn.execute("select from pg_roles where rolname = %s", (cfg.practice_role,))
        if await found.fetchone() is None:
            role, shop = sql.Identifier(cfg.practice_role), sql.Identifier(cfg.pg_role)
            await conn.execute(sql.SQL("create role {} login").format(role))
            await conn.execute(
                sql.SQL("grant {} to {} with inherit true, set false").format(shop, role))


@asynccontextmanager
async def fresh_copy(cfg):
    name = f"{cfg.database}_copy_{uuid.uuid4().hex[:8]}"
    await _make_practice_role(cfg)
    await copy(cfg, cfg.snapshot, name)
    try:
        yield name
    finally:
        await drop(cfg, name)
        # A role may change its own settings, and those outlive the copy.
        await _admin(
            cfg, sql.SQL("alter role {} reset all").format(sql.Identifier(cfg.practice_role)))
