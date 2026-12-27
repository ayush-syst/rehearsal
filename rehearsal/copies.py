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
async def fresh_copy(cfg):
    name = f"{cfg.database}_copy_{uuid.uuid4().hex[:8]}"
    await copy(cfg, cfg.snapshot, name)
    try:
        yield name
    finally:
        await drop(cfg, name)
        # A role may change its own settings, and those outlive the copy.
        await _admin(cfg, sql.SQL("alter role {} reset all").format(sql.Identifier(cfg.pg_role)))
