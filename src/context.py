# -*- coding: utf-8 -*-
"""M2 · 上下文组装：商品卡 + FAQ + 订单 + 买家记忆 + 最近对话。

每轮对话把这些一起注入 prompt → 解决「切窗口上下文丢失」「跨会话记忆」。
"""
from __future__ import annotations

import json
import re

from . import db
from .knowledge import build_context as kb_context


def _fmt_order(o: dict) -> str:
    track = f"；运单号 {o['tracking_no']}" if o.get("tracking_no") else "；暂无运单号"
    return f"订单 {o['order_no']}｜商品 {o.get('product_id')}｜状态：{o.get('status')}{track}"


def history_text(conversation_id: str | None, n: int = 4) -> str:
    """给意图识别用的简短对话历史。"""
    if not conversation_id:
        return ""
    msgs = [m for m in db.get_messages(conversation_id) if (m.get("content") or "").strip()]
    msgs = msgs[-n:]
    return " / ".join(f"{'买家' if m['role'] == 'buyer' else '卖家'}：{m['content']}" for m in msgs)


def build_context(product_id: str, question: str, conversation_id: str | None = None):
    """返回 (prompt 用资料文本, FAQ hits)。"""
    core, hits = kb_context(product_id, question)
    parts = [core]

    # 订单：只给「消息里点名的订单」或「当前会话买家的订单」，不能把别的买家的订单塞进来
    orders = []
    m = re.search(r"[A-Za-z]{2}\d{6,}", question or "")
    if m:
        o = db.get_order(m.group(0).upper())
        if o:
            orders = [o]
    if not orders and conversation_id:
        conv0 = db.get_conversation(conversation_id)
        if conv0 and conv0.get("buyer_id"):
            orders = [o for o in db.list_orders(product_id)
                      if o.get("buyer_id") == conv0["buyer_id"]]
    if orders:
        parts.append("【订单】\n" + "\n".join(_fmt_order(o) for o in orders))

    if conversation_id:
        conv = db.get_conversation(conversation_id)
        if conv:
            buyer_id = conv.get("buyer_id") or ""
            mem = db.get_buyer_memory(buyer_id) if buyer_id else None
            if mem:
                raw_tags = mem.get("tags") or "[]"
                try:
                    tags = json.loads(raw_tags) if isinstance(raw_tags, str) else raw_tags
                except Exception:
                    tags = []
                line = (f"【买家记忆】上次看过的商品：{mem.get('last_product_id') or '—'}；"
                        f"上次意图：{mem.get('last_intent') or '—'}；"
                        f"标签：{'、'.join(tags) if tags else '无'}")
                if mem.get("last_product_id") and mem["last_product_id"] != product_id:
                    line += (f"\n⚠️ 注意：买家上一轮看的是另一个商品（{mem['last_product_id']}），"
                             f"当前窗口是 {product_id}，不要混用两件商品的信息。")
                parts.append(line)
            else:
                parts.append("【买家记忆】新客，暂无历史记录")

            msgs = [m for m in db.get_messages(conversation_id) if (m.get("content") or "").strip()]
            recent = msgs[-6:]
            if recent:
                lines = [f"{'买家' if m['role'] == 'buyer' else '卖家'}：{m['content']}" for m in recent]
                parts.append("【最近对话】\n" + "\n".join(lines))

    return "\n\n".join(parts), hits


# ---------- 买家记忆更新 ----------
_TAG_BY_INTENT = {
    "price_ask": "高意向",
    "detail": "高意向",
    "bargain": "议价中",
    "order": "已咨询订单",
    "shipping": "已咨询发货",
}


def update_memory(buyer_id: str, product_id: str, intent: str) -> None:
    """一轮对话后更新买家记忆：last_product_id / last_intent / tags。"""
    if not buyer_id:
        return
    old = db.get_buyer_memory(buyer_id) or {}
    try:
        tags = json.loads(old.get("tags") or "[]") if isinstance(old.get("tags"), str) else (old.get("tags") or [])
    except Exception:
        tags = []
    add = _TAG_BY_INTENT.get(intent)
    if add and add not in tags:
        tags.append(add)
    db.save_buyer_memory(buyer_id, last_product_id=product_id, last_intent=intent, tags=tags)
