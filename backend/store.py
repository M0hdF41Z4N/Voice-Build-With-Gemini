"""saathi DB: tickets, reminders, outbox, audit log. The only module with SQL."""
import json
from datetime import date
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend import config

SCHEMA = Path(__file__).resolve().parent.parent / "data" / "schema.sql"


async def _connect() -> psycopg.AsyncConnection:
    # shortcut: one connection per call, fine for a 5-session demo; add a pool (psycopg_pool) if load grows
    return await psycopg.AsyncConnection.connect(config.DATABASE_URL, row_factory=dict_row, connect_timeout=5)


async def init_schema() -> None:
    async with await _connect() as conn:
        await conn.execute(SCHEMA.read_text())


async def upsert_tickets(tickets: list[dict]) -> None:
    async with await _connect() as conn:
        for t in tickets:
            await conn.execute(
                "insert into tickets(id, file_id, subject, status, opened_on) values (%s, %s, %s, %s, %s) "
                "on conflict (id) do update set file_id = excluded.file_id, subject = excluded.subject, "
                "status = excluded.status, opened_on = excluded.opened_on",
                (t["id"], t["file_id"], t["subject"], t["status"], t["opened_on"]),
            )


async def open_tickets(file_id: str) -> list[dict]:
    async with await _connect() as conn:
        cur = await conn.execute(
            "select id, subject, status, opened_on::text from tickets where file_id = %s and status = 'open' order by opened_on",
            (file_id,),
        )
        return await cur.fetchall()


async def reminded_on(file_id: str, day: date) -> bool:
    """True if a reminder for this file was already created on `day` (IST), so auto actions run once a day."""
    async with await _connect() as conn:
        cur = await conn.execute(
            "select 1 from reminders where file_id = %s and (created_at at time zone 'Asia/Kolkata')::date = %s",
            (file_id, day),
        )
        return await cur.fetchone() is not None


async def add_reminder(file_id: str, due_on: date, text: str) -> int:
    async with await _connect() as conn:
        cur = await conn.execute(
            "insert into reminders(file_id, due_on, text) values (%s, %s, %s) returning id", (file_id, due_on, text)
        )
        return (await cur.fetchone())["id"]


async def add_outbox(file_id: str, channel: str, to_last4: str, body: str, status: str) -> int:
    async with await _connect() as conn:
        cur = await conn.execute(
            "insert into outbox(file_id, channel, to_last4, body, status) values (%s, %s, %s, %s, %s) returning id",
            (file_id, channel, to_last4, body, status),
        )
        return (await cur.fetchone())["id"]


async def audit(session_id: str, kind: str, payload: dict) -> None:
    async with await _connect() as conn:
        await conn.execute(
            "insert into audit_log(session_id, kind, payload) values (%s, %s, %s)",
            (session_id, kind, json.dumps(payload, ensure_ascii=False, default=str)),
        )


async def reset() -> None:
    """Demo reset: empty reminders and outbox. audit_log is append-only and kept."""
    async with await _connect() as conn:
        await conn.execute("truncate reminders, outbox restart identity")
