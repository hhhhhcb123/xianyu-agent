# -*- coding: utf-8 -*-
"""SQLite 数据层：商品 / FAQ / 订单 / 会话 / 消息 / 建议 / 接管 / 买家记忆 / 事件。

M1 只用前两张表 + 会话/消息样例；其余表先建好，供 M2-M4 使用。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from .config import DATA_DIR, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    price REAL NOT NULL,
    floor_price REAL,
    condition TEXT,
    specs TEXT,
    shipping TEXT,
    after_sale TEXT,
    status TEXT DEFAULT 'on_sale',
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS faqs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    tags TEXT
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no TEXT UNIQUE NOT NULL,
    product_id TEXT,
    buyer_id TEXT,
    status TEXT,
    tracking_no TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    buyer_id TEXT,
    buyer_name TEXT,
    product_id TEXT,
    status TEXT DEFAULT 'listening',
    last_message_at TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT,
    images TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER,
    conversation_id TEXT,
    intent TEXT,
    reply TEXT,
    evidence TEXT,
    confidence REAL,
    status TEXT DEFAULT 'draft',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS takeovers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT,
    reason TEXT,
    created_at TEXT,
    resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS buyer_memory (
    buyer_id TEXT PRIMARY KEY,
    last_product_id TEXT,
    tags TEXT,
    last_intent TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT,
    type TEXT,
    payload TEXT,
    created_at TEXT
);
"""

ALL_TABLES = ["products", "faqs", "orders", "conversations", "messages",
              "suggestions", "takeovers", "buyer_memory", "events"]


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = connect()
    con.executescript(SCHEMA)
    con.commit()
    con.close()


def clear_all() -> None:
    con = connect()
    for t in ALL_TABLES:
        con.execute(f"DELETE FROM {t}")
    con.commit()
    con.close()


# ---------- 商品 ----------
def list_products():
    con = connect()
    rows = con.execute("SELECT * FROM products ORDER BY id").fetchall()
    con.close()
    return [dict(r) for r in rows]


def get_product(product_id: str):
    con = connect()
    r = con.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    con.close()
    return dict(r) if r else None


# ---------- FAQ ----------
def list_faqs(product_id: str | None = None):
    """不给 product_id → 全部；给了 → 该商品专属 + 通用（product_id IS NULL）。"""
    con = connect()
    if product_id is None:
        rows = con.execute("SELECT * FROM faqs ORDER BY id").fetchall()
    else:
        rows = con.execute(
            "SELECT * FROM faqs WHERE product_id=? OR product_id IS NULL ORDER BY id",
            (product_id,),
        ).fetchall()
    con.close()
    return [dict(r) for r in rows]


# ---------- 订单 ----------
def get_order(order_no: str):
    con = connect()
    r = con.execute("SELECT * FROM orders WHERE order_no=?", (order_no,)).fetchone()
    con.close()
    return dict(r) if r else None


def list_orders(product_id: str | None = None):
    con = connect()
    if product_id:
        rows = con.execute("SELECT * FROM orders WHERE product_id=? ORDER BY id", (product_id,)).fetchall()
    else:
        rows = con.execute("SELECT * FROM orders ORDER BY id").fetchall()
    con.close()
    return [dict(r) for r in rows]


# ---------- 会话 / 消息 ----------
def get_conversation(conv_id: str):
    con = connect()
    r = con.execute("SELECT * FROM conversations WHERE id=?", (conv_id,)).fetchone()
    con.close()
    return dict(r) if r else None


def list_conversations():
    con = connect()
    rows = con.execute("SELECT * FROM conversations ORDER BY last_message_at DESC, id").fetchall()
    con.close()
    return [dict(r) for r in rows]


def set_conversation_status(conv_id: str, status: str) -> None:
    con = connect()
    con.execute("UPDATE conversations SET status=? WHERE id=?", (status, conv_id))
    con.commit()
    con.close()


def set_conversation_product(conv_id: str, product_id: str) -> None:
    con = connect()
    con.execute("UPDATE conversations SET product_id=? WHERE id=?", (product_id, conv_id))
    con.commit()
    con.close()


def get_or_create_conversation(conv_id: str, buyer_id: str, buyer_name: str, product_id: str):
    con = connect()
    r = con.execute("SELECT * FROM conversations WHERE id=?", (conv_id,)).fetchone()
    if not r:
        con.execute(
            "INSERT INTO conversations (id, buyer_id, buyer_name, product_id, status, created_at) "
            "VALUES (?,?,?,?,'listening',?)",
            (conv_id, buyer_id, buyer_name, product_id, now()),
        )
        con.commit()
        r = con.execute("SELECT * FROM conversations WHERE id=?", (conv_id,)).fetchone()
    con.close()
    return dict(r)


def add_message(conv_id: str, role: str, content: str, images: list | None = None) -> int:
    con = connect()
    cur = con.execute(
        "INSERT INTO messages (conversation_id, role, content, images, created_at) VALUES (?,?,?,?,?)",
        (conv_id, role, content, json.dumps(images, ensure_ascii=False) if images else None, now()),
    )
    con.execute("UPDATE conversations SET last_message_at=? WHERE id=?", (now(), conv_id))
    con.commit()
    mid = cur.lastrowid
    con.close()
    return mid


def get_messages(conv_id: str):
    con = connect()
    rows = con.execute(
        "SELECT * FROM messages WHERE conversation_id=? ORDER BY id", (conv_id,)
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


# ---------- 事件 ----------
def add_event(conversation_id: str | None, type_: str, payload: str = "") -> None:
    con = connect()
    con.execute(
        "INSERT INTO events (conversation_id, type, payload, created_at) VALUES (?,?,?,?)",
        (conversation_id, type_, payload, now()),
    )
    con.commit()
    con.close()


def list_events(type_: str | None = None, conversation_id: str | None = None):
    con = connect()
    sql = "SELECT * FROM events"
    cond, params = [], []
    if type_:
        cond.append("type=?"); params.append(type_)
    if conversation_id:
        cond.append("conversation_id=?"); params.append(conversation_id)
    if cond:
        sql += " WHERE " + " AND ".join(cond)
    sql += " ORDER BY id"
    rows = con.execute(sql, params).fetchall()
    con.close()
    return [dict(r) for r in rows]


# ---------- 回复建议 ----------
def add_suggestion(conversation_id: str, message_id: int | None, intent: str, reply: str,
                   evidence: str = "", confidence: float = 0.0, status: str = "draft") -> int:
    con = connect()
    cur = con.execute(
        "INSERT INTO suggestions (message_id, conversation_id, intent, reply, evidence, confidence, status, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (message_id, conversation_id, intent, reply, evidence[:4000], confidence, status, now()),
    )
    con.commit()
    sid = cur.lastrowid
    con.close()
    return sid


def list_suggestions(conversation_id: str | None = None, limit: int = 50):
    con = connect()
    if conversation_id:
        rows = con.execute("SELECT * FROM suggestions WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
                           (conversation_id, limit)).fetchall()
    else:
        rows = con.execute("SELECT * FROM suggestions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    con.close()
    return [dict(r) for r in rows]


def set_suggestion_status(suggestion_id: int, status: str) -> None:
    con = connect()
    con.execute("UPDATE suggestions SET status=? WHERE id=?", (status, int(suggestion_id)))
    con.commit()
    con.close()


# ---------- 接管记录 ----------
def add_takeover(conversation_id: str, reason: str) -> int:
    con = connect()
    cur = con.execute("INSERT INTO takeovers (conversation_id, reason, created_at) VALUES (?,?,?)",
                      (conversation_id, reason, now()))
    con.commit()
    tid = cur.lastrowid
    con.close()
    return tid


# ---------- 买家记忆（跨窗口 / 跨会话） ----------
def get_buyer_memory(buyer_id: str):
    con = connect()
    r = con.execute("SELECT * FROM buyer_memory WHERE buyer_id=?", (buyer_id,)).fetchone()
    con.close()
    return dict(r) if r else None


def save_buyer_memory(buyer_id: str, last_product_id: str | None = None,
                      last_intent: str | None = None, tags: list[str] | None = None) -> None:
    cases: list = []
    params: list = []
    if last_product_id is not None:
        cases.append("last_product_id=?"); params.append(last_product_id)
    if last_intent is not None:
        cases.append("last_intent=?"); params.append(last_intent)
    if tags is not None:
        cases.append("tags=?"); params.append(json.dumps(tags, ensure_ascii=False))
    cases.append("updated_at=?"); params.append(now())
    con = connect()
    r = con.execute("SELECT buyer_id FROM buyer_memory WHERE buyer_id=?", (buyer_id,)).fetchone()
    if r:
        con.execute(f"UPDATE buyer_memory SET {', '.join(cases)} WHERE buyer_id=?",
                    (*params, buyer_id))
    else:
        con.execute("INSERT INTO buyer_memory (buyer_id, updated_at) VALUES (?,?)", (buyer_id, now()))
        con.execute(f"UPDATE buyer_memory SET {', '.join(cases)} WHERE buyer_id=?",
                    (*params, buyer_id))
    con.commit()
    con.close()
