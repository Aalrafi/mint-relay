import json
import os
import sqlite3
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DB_PATH = os.path.join(DATA, "ghost.db")

DEFAULT_SETTINGS = {
    "lang": "bn",
    "theme": "dark",
    "currency": "USD",
    "offer_live": True,
    "offer_ended": True,
    "red_packet": False,
    "hd_png": True,
    "rebound_guard": True,
    "snipe_armed": False,
    "snipe_min_profit": 0.25,
}


def connect():
    os.makedirs(DATA, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init():
    con = connect()
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            telegram_id TEXT UNIQUE,
            name TEXT,
            created_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS settings (
            user_id INTEGER PRIMARY KEY,
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS wallets (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            slot INTEGER NOT NULL,
            address TEXT,
            handle TEXT,
            nickname TEXT,
            is_main INTEGER DEFAULT 0,
            connected INTEGER DEFAULT 0,
            session_dir TEXT,
            created_at INTEGER,
            UNIQUE(user_id, slot)
        );
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            wallet_id INTEGER,
            project TEXT,
            status TEXT,
            mode TEXT,
            reward_usdt REAL DEFAULT 0,
            fee_usdt REAL DEFAULT 0,
            net_usdt REAL DEFAULT 0,
            mint_tx TEXT,
            sell_tx TEXT,
            detail TEXT,
            created_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS payouts (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            amount_usdt REAL,
            status TEXT,
            address TEXT,
            tx TEXT,
            created_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS quotes (
            id INTEGER PRIMARY KEY,
            mint_bnb REAL,
            sell_bnb REAL,
            created_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS audit (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            action TEXT,
            detail TEXT,
            created_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )
    con.commit()
    con.close()


def user_for(telegram_id, name):
    con = connect()
    row = con.execute("SELECT * FROM users WHERE telegram_id = ?", (str(telegram_id),)).fetchone()
    if not row:
        con.execute(
            "INSERT INTO users (telegram_id, name, created_at) VALUES (?, ?, ?)",
            (str(telegram_id), name or "Operator", int(time.time())),
        )
        con.commit()
        row = con.execute("SELECT * FROM users WHERE telegram_id = ?", (str(telegram_id),)).fetchone()
        con.execute(
            "INSERT OR IGNORE INTO settings (user_id, data) VALUES (?, ?)",
            (row["id"], json.dumps(DEFAULT_SETTINGS)),
        )
        con.commit()
    con.close()
    return dict(row)


def settings(user_id):
    con = connect()
    row = con.execute("SELECT data FROM settings WHERE user_id = ?", (user_id,)).fetchone()
    con.close()
    data = dict(DEFAULT_SETTINGS)
    if row:
        data.update(json.loads(row["data"]))
    return data


def save_settings(user_id, patch):
    data = settings(user_id)
    for key, value in patch.items():
        if key in DEFAULT_SETTINGS:
            data[key] = value
    con = connect()
    con.execute(
        "INSERT INTO settings (user_id, data) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET data = excluded.data",
        (user_id, json.dumps(data)),
    )
    con.commit()
    con.close()
    return data


def wallets(user_id):
    con = connect()
    rows = con.execute(
        "SELECT * FROM wallets WHERE user_id = ? ORDER BY is_main DESC, slot ASC",
        (user_id,),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def add_wallet(user_id, session_dir):
    con = connect()
    slot = con.execute(
        "SELECT COALESCE(MAX(slot), 0) + 1 AS n FROM wallets WHERE user_id = ?",
        (user_id,),
    ).fetchone()["n"]
    main = 1 if slot == 1 else 0
    con.execute(
        """INSERT INTO wallets (user_id, slot, is_main, connected, session_dir, created_at)
           VALUES (?, ?, ?, 0, ?, ?)""",
        (user_id, slot, main, session_dir, int(time.time())),
    )
    con.commit()
    row = con.execute(
        "SELECT * FROM wallets WHERE user_id = ? AND slot = ?",
        (user_id, slot),
    ).fetchone()
    con.close()
    return dict(row)


def update_wallet(wallet_id, **fields):
    if not fields:
        return
    cols = ", ".join("%s = ?" % k for k in fields)
    con = connect()
    con.execute("UPDATE wallets SET %s WHERE id = ?" % cols, (*fields.values(), wallet_id))
    con.commit()
    con.close()


def wallet(wallet_id, user_id):
    con = connect()
    row = con.execute(
        "SELECT * FROM wallets WHERE id = ? AND user_id = ?",
        (wallet_id, user_id),
    ).fetchone()
    con.close()
    return dict(row) if row else None


def set_main(user_id, wallet_id):
    con = connect()
    con.execute("UPDATE wallets SET is_main = 0 WHERE user_id = ?", (user_id,))
    con.execute(
        "UPDATE wallets SET is_main = 1 WHERE id = ? AND user_id = ?",
        (wallet_id, user_id),
    )
    con.commit()
    con.close()


def delete_wallet(user_id, wallet_id):
    con = connect()
    con.execute("DELETE FROM wallets WHERE id = ? AND user_id = ?", (wallet_id, user_id))
    con.commit()
    con.close()


def add_order(user_id, **fields):
    con = connect()
    cur = con.execute(
        """INSERT INTO orders
           (user_id, wallet_id, project, status, mode, reward_usdt, fee_usdt, net_usdt, mint_tx, sell_tx, detail, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            user_id,
            fields.get("wallet_id"),
            fields.get("project", "YiBin"),
            fields.get("status", "dry_run"),
            fields.get("mode", "dry-run"),
            fields.get("reward_usdt", 0),
            fields.get("fee_usdt", 0),
            fields.get("net_usdt", 0),
            fields.get("mint_tx"),
            fields.get("sell_tx"),
            fields.get("detail", ""),
            int(time.time()),
        ),
    )
    con.commit()
    order_id = cur.lastrowid
    con.close()
    return order_id


def orders(user_id, limit=30):
    con = connect()
    rows = con.execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def payouts(user_id):
    con = connect()
    rows = con.execute(
        "SELECT * FROM payouts WHERE user_id = ? ORDER BY id DESC LIMIT 30",
        (user_id,),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def add_payout(user_id, amount, status, address, tx=None):
    con = connect()
    con.execute(
        "INSERT INTO payouts (user_id, amount_usdt, status, address, tx, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, amount, status, address, tx, int(time.time())),
    )
    con.commit()
    con.close()


def remember_quote(mint_bnb, sell_bnb):
    con = connect()
    con.execute(
        "INSERT INTO quotes (mint_bnb, sell_bnb, created_at) VALUES (?, ?, ?)",
        (mint_bnb, sell_bnb, int(time.time())),
    )
    con.execute("DELETE FROM quotes WHERE id NOT IN (SELECT id FROM quotes ORDER BY id DESC LIMIT 40)")
    con.commit()
    rows = con.execute("SELECT mint_bnb, sell_bnb, created_at FROM quotes ORDER BY id ASC").fetchall()
    con.close()
    return [dict(r) for r in rows]


def quotes():
    con = connect()
    rows = con.execute("SELECT mint_bnb, sell_bnb, created_at FROM quotes ORDER BY id ASC").fetchall()
    con.close()
    return [dict(r) for r in rows]


def audit(user_id, action, detail):
    con = connect()
    con.execute(
        "INSERT INTO audit (user_id, action, detail, created_at) VALUES (?, ?, ?, ?)",
        (user_id, action, detail[:2000], int(time.time())),
    )
    con.commit()
    con.close()


def meta_get(key, default=None):
    con = connect()
    row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    con.close()
    return row["value"] if row else default


def meta_set(key, value):
    con = connect()
    con.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )
    con.commit()
    con.close()


def leaderboard():
    con = connect()
    rows = con.execute(
        """
        SELECT u.name, u.telegram_id,
               COUNT(o.id) AS runs,
               COALESCE(SUM(CASE WHEN o.mode = 'live' AND o.status = 'credited' THEN o.net_usdt ELSE 0 END), 0) AS net
        FROM users u
        LEFT JOIN orders o ON o.user_id = u.id
        GROUP BY u.id
        ORDER BY net DESC, runs DESC
        """
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]
