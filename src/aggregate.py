# -*- coding: utf-8 -*-
"""M2 · 连续输入聚合：同一会话里，买家连续发的多条短消息按时间窗合并成一轮。"""
from __future__ import annotations

from datetime import datetime

DEFAULT_WINDOW_S = 2.5


def _ts(s: str | None):
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def aggregate_messages(messages: list[dict], window_s: float = DEFAULT_WINDOW_S) -> list[dict]:
    """把消息列表聚合成「轮」。

    - 买家的连续消息：相邻两条时间差 <= window_s → 合并成一条 turn（text 用 " ；" 连接）
    - 其它 role（seller / assistant）不合并，直接成一轮
    - 返回: [{role, text, message_ids, start_at}]，按原顺序
    """
    turns: list[dict] = []
    buf: list[dict] = []
    last_ts = None

    def flush():
        nonlocal buf, last_ts
        if buf:
            turns.append({
                "role": "buyer",
                "text": " ；".join((m.get("content") or "") for m in buf).strip(),
                "message_ids": [m.get("id") for m in buf],
                "start_at": buf[0].get("created_at"),
            })
            buf = []
            last_ts = None

    for m in messages:
        role = m.get("role")
        if role != "buyer":
            flush()
            turns.append({
                "role": role,
                "text": m.get("content") or "",
                "message_ids": [m.get("id")],
                "start_at": m.get("created_at"),
            })
            continue
        ts = _ts(m.get("created_at"))
        if buf and (ts is None or last_ts is None or (ts - last_ts).total_seconds() <= window_s):
            buf.append(m)
        else:
            flush()
            buf.append(m)
        last_ts = ts

    flush()
    return turns


def test_aggregate() -> None:
    """不依赖 DB 的小自测：3 条连发 → 1 轮；中间隔 5s 的另起一轮；seller 消息打断。"""
    ms = [
        {"id": 1, "role": "buyer", "content": "在吗", "created_at": "2026-12-28 10:00:00"},
        {"id": 2, "role": "buyer", "content": "还有吗", "created_at": "2026-12-28 10:00:01"},
        {"id": 3, "role": "buyer", "content": "能便宜吗", "created_at": "2026-12-28 10:00:02"},
        {"id": 4, "role": "seller", "content": "在的", "created_at": "2026-12-28 10:00:05"},
        {"id": 5, "role": "buyer", "content": "多少钱", "created_at": "2026-12-28 10:00:06"},
        {"id": 6, "role": "buyer", "content": "包邮吗", "created_at": "2026-12-28 10:00:20"},
    ]
    turns = aggregate_messages(ms)
    assert len(turns) == 4, turns
    assert turns[0]["text"].startswith("在吗") and "能便宜吗" in turns[0]["text"]
    assert turns[0]["message_ids"] == [1, 2, 3]
    assert turns[1]["role"] == "seller" and turns[1]["text"] == "在的"
    assert turns[2]["message_ids"] == [5] and turns[2]["text"] == "多少钱"
    assert turns[3]["message_ids"] == [6] and turns[3]["text"] == "包邮吗"
    print("aggregate test passed:", [(t["role"], t["text"]) for t in turns])


if __name__ == "__main__":
    test_aggregate()
