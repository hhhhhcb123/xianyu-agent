# -*- coding: utf-8 -*-
"""M4 · 沉默买家跟进（FR-08）：≥24h 没动静的高意向买家，只跟进一次。"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from . import db


def _parse(s):
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _tags_of(buyer_id: str) -> list[str]:
    mem = db.get_buyer_memory(buyer_id) or {}
    try:
        return json.loads(mem.get("tags") or "[]")
    except Exception:
        return []


def candidates(hours: int = 24, now: datetime | None = None) -> list[dict]:
    """返回：≥hours 未活跃 且（高意向/议价中）且还没跟进过的会话。"""
    now = now or datetime.now()
    out = []
    for c in db.list_conversations():
        last = _parse(c.get("last_message_at"))
        if not last or now - last < timedelta(hours=hours):
            continue
        if not any(t in _tags_of(c.get("buyer_id") or "") for t in ("高意向", "议价中")):
            continue
        if db.list_events(type_="followup", conversation_id=c["id"]):
            continue  # 每个会话只跟进一次
        out.append(c)
    return out


def build_followup(conversation: dict) -> str:
    p = db.get_product(conversation.get("product_id") or "") or {}
    return f"您好～之前您咨询的「{p.get('title', '商品')}」还在的，有什么想了解的可以随时问我哈～"


def mark_followup(conversation: dict, text: str) -> None:
    db.add_event(conversation["id"], "followup", json.dumps({"text": text}, ensure_ascii=False))
