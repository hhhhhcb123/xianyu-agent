# -*- coding: utf-8 -*-
"""M4 · 服务层：买家消息 → pipeline → 事件/建议/接管记录落库（看板数据来源）。"""
from __future__ import annotations

import json
import time

from . import db
from .pipeline import run_turn


def handle_buyer_message(conversation_id: str, text: str,
                         image_description: str | None = None,
                         image_path: str | None = None) -> dict:
    conv = db.get_conversation(conversation_id)
    if not conv:
        raise ValueError(f"会话不存在：{conversation_id}")
    mid = db.add_message(conversation_id, "buyer", text)

    t0 = time.time()
    res = run_turn(conv.get("product_id") or "", text, conversation_id, update_memory=True,
                   image_path=image_path, image_description=image_description)
    res["latency_s"] = round(time.time() - t0, 2)
    res["message_id"] = mid

    db.add_event(conversation_id, "turn", json.dumps({
        "question": text,
        "intent": res.get("intent", ""),
        "confidence": res.get("confidence", 0),
        "needs_human": bool(res.get("needs_human")),
        "handoff_reason": res.get("handoff_reason") or "",
        "review_pass": res.get("review_pass"),
        "latency_s": res["latency_s"],
        "reply": res.get("reply") or "",
    }, ensure_ascii=False))

    sid = db.add_suggestion(
        conversation_id, mid, res.get("intent", "") or "", res.get("reply") or "",
        res.get("context") or "", float(res.get("confidence") or 0),
        "needs_human" if res.get("needs_human") else "draft",
    )
    res["suggestion_id"] = sid

    if res.get("needs_human"):
        db.add_takeover(conversation_id, res.get("handoff_reason") or "")
    return res
