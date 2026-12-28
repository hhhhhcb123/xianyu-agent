# -*- coding: utf-8 -*-
"""M4 · 监听循环：连续输入聚合 → 多会话并发处理。

（真机上消息来自 rpa.find_xianyu_windows；这里提供 process_batch 供模拟输入 /
   RPA 适配器喂数据，同一会话的连续买家消息会先按 2.5s 聚合。）
"""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from .aggregate import aggregate_messages
from .service import handle_buyer_message


def process_batch(batch: list[dict], max_workers: int = 3) -> list[dict]:
    """batch: [{conversation_id, text, created_at}] → 逐会话聚合成轮 → 并发处理。

    返回每个「聚合后 turn」的结果摘要。
    """
    by_conv: dict[str, list[dict]] = defaultdict(list)
    for i, m in enumerate(batch):
        by_conv[m["conversation_id"]].append({
            "id": i, "role": "buyer", "content": m["text"],
            "created_at": m.get("created_at", ""),
        })

    tasks: list[tuple[str, str]] = []
    for cid, ms in by_conv.items():
        for turn in aggregate_messages(ms):
            if turn["role"] == "buyer":
                tasks.append((cid, turn["text"]))

    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(handle_buyer_message, cid, text): (cid, text) for cid, text in tasks}
        for fut in as_completed(futs):
            cid, text = futs[fut]
            try:
                r = fut.result()
                results.append({
                    "conversation_id": cid, "text": text, "ok": True,
                    "intent": r.get("intent"), "needs_human": bool(r.get("needs_human")),
                    "handoff_reason": r.get("handoff_reason") or "",
                    "reply": (r.get("reply") or "")[:120], "latency_s": r.get("latency_s"),
                })
            except Exception as e:
                results.append({"conversation_id": cid, "text": text, "ok": False,
                                "error": str(e)[:200]})
    return results


def demo_batch() -> list[dict]:
    """模拟「监听拿到的」几条消息（含同会话连发，用来测聚合）。"""
    return [
        {"conversation_id": "c-001", "text": "在吗", "created_at": "2026-12-28 16:00:00"},
        {"conversation_id": "c-001", "text": "这个耳机多少钱", "created_at": "2026-12-28 16:00:01"},
        {"conversation_id": "c-002", "text": "Switch 是日版吗", "created_at": "2026-12-28 16:00:00"},
        {"conversation_id": "c-003", "text": "电池健康多少", "created_at": "2026-12-28 16:00:02"},
        {"conversation_id": "c-003", "text": "能便宜点吗", "created_at": "2026-12-28 16:00:03"},
    ]
