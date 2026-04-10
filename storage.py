"""
Async SQLite persistence layer.

Tables:
  wallets      — tracked wallet/deployer addresses
  seen_txs     — dedup table to avoid duplicate alerts
  alert_chats  — Telegram chat IDs that receive alerts
"""

import time
import aiosqlite
from config import DATABASE_PATH


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS wallets (
    address      TEXT NOT NULL,
    chain        TEXT NOT NULL,
    label        TEXT NOT NULL DEFAULT '',
    wallet_type  TEXT NOT NULL DEFAULT 'smart_money',  -- 'smart_money' | 'deployer'
    added_at     INTEGER NOT NULL DEFAULT (strftime('%s','now')),
    active       INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (address, chain)
);

CREATE TABLE IF NOT EXISTS seen_txs (
    tx_hash  TEXT NOT NULL,
    chain    TEXT NOT NULL,
    seen_at  INTEGER NOT NULL DEFAULT (strftime('%s','now')),
    PRIMARY KEY (tx_hash, chain)
);

CREATE TABLE IF NOT EXISTS alert_chats (
    chat_id   INTEGER PRIMARY KEY,
    added_at  INTEGER NOT NULL DEFAULT (strftime('%s','now'))
);
"""


async def init_db() -> None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.executescript(_SCHEMA)
        await db.commit()


# ---------------------------------------------------------------------------
# Wallets
# ---------------------------------------------------------------------------

async def add_wallet(address: str, chain: str, label: str = "", wallet_type: str = "smart_money") -> bool:
    """Insert or re-activate a wallet. Returns True if newly inserted."""
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cur = await db.execute(
            "SELECT active FROM wallets WHERE address = ? AND chain = ?",
            (address.lower(), chain),
        )
        row = await cur.fetchone()
        if row is None:
            await db.execute(
                "INSERT INTO wallets (address, chain, label, wallet_type) VALUES (?, ?, ?, ?)",
                (address.lower(), chain, label, wallet_type),
            )
            await db.commit()
            return True
        # Re-activate if it was removed
        await db.execute(
            "UPDATE wallets SET active = 1, label = ?, wallet_type = ? WHERE address = ? AND chain = ?",
            (label, wallet_type, address.lower(), chain),
        )
        await db.commit()
        return row[0] == 0   # True only if it was previously inactive


async def remove_wallet(address: str, chain: str) -> bool:
    """Soft-delete a wallet. Returns True if it existed."""
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cur = await db.execute(
            "SELECT active FROM wallets WHERE address = ? AND chain = ?",
            (address.lower(), chain),
        )
        row = await cur.fetchone()
        if row is None:
            return False
        await db.execute(
            "UPDATE wallets SET active = 0 WHERE address = ? AND chain = ?",
            (address.lower(), chain),
        )
        await db.commit()
        return True


async def list_wallets(chain: str | None = None) -> list[dict]:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        if chain:
            cur = await db.execute(
                "SELECT * FROM wallets WHERE active = 1 AND chain = ? ORDER BY added_at",
                (chain,),
            )
        else:
            cur = await db.execute(
                "SELECT * FROM wallets WHERE active = 1 ORDER BY chain, added_at"
            )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def get_wallet(address: str, chain: str) -> dict | None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM wallets WHERE address = ? AND chain = ? AND active = 1",
            (address.lower(), chain),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


# ---------------------------------------------------------------------------
# Seen transactions (dedup)
# ---------------------------------------------------------------------------

async def is_tx_seen(tx_hash: str, chain: str) -> bool:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cur = await db.execute(
            "SELECT 1 FROM seen_txs WHERE tx_hash = ? AND chain = ?",
            (tx_hash.lower(), chain),
        )
        return await cur.fetchone() is not None


async def mark_tx_seen(tx_hash: str, chain: str) -> None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO seen_txs (tx_hash, chain) VALUES (?, ?)",
            (tx_hash.lower(), chain),
        )
        await db.commit()


async def prune_seen_txs(older_than_days: int = 7) -> None:
    """Remove old seen-tx records to keep the table lean."""
    cutoff = int(time.time()) - older_than_days * 86400
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute("DELETE FROM seen_txs WHERE seen_at < ?", (cutoff,))
        await db.commit()


# ---------------------------------------------------------------------------
# Alert chats
# ---------------------------------------------------------------------------

async def add_alert_chat(chat_id: int) -> bool:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cur = await db.execute(
            "SELECT 1 FROM alert_chats WHERE chat_id = ?", (chat_id,)
        )
        if await cur.fetchone():
            return False
        await db.execute("INSERT INTO alert_chats (chat_id) VALUES (?)", (chat_id,))
        await db.commit()
        return True


async def remove_alert_chat(chat_id: int) -> bool:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cur = await db.execute(
            "SELECT 1 FROM alert_chats WHERE chat_id = ?", (chat_id,)
        )
        if not await cur.fetchone():
            return False
        await db.execute("DELETE FROM alert_chats WHERE chat_id = ?", (chat_id,))
        await db.commit()
        return True


async def get_alert_chats() -> list[int]:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cur = await db.execute("SELECT chat_id FROM alert_chats")
        rows = await cur.fetchall()
        return [r[0] for r in rows]
