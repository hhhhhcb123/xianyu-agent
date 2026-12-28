# -*- coding: utf-8 -*-
"""网页监听 Ingestion（单次）：读取 tools/edge_dump.ps1 导出的控件树 JSON →
解析 → 去重 → 商品映射 → 调 pipeline → 落库 → 写 data/web_watch_state.json。

真正轮询 Edge 的是 PowerShell（Medium 完整性才能读 Edge 的 UIA 内容）：
    tools/web_watch.ps1  —  每 N 秒调用 edge_dump.ps1，再调用本模块 --tree <json>

单独调试一次：
    python -m src.im_web_watch --tree .tmp_web/edge_latest.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

from . import db
from .im_web import NOTICE_CONTACTS, parse_web_chat
from . import web_state
from .service import handle_buyer_message

ACTION_TEXT = {
    "processed": "已生成 AI 建议（只出建议，未自动发送）",
    "processed_before": "这段消息已处理过，等待对方新消息",
    "unmapped": "读到了对方消息，但还没配置「会话 → 商品」映射，未调用 AI",
    "waiting": "当前没有待回复的对方消息（最后一条是我方或系统）",
    "skipped_notice": "当前是「通知消息」等系统会话，已跳过",
    "image_pending": "对方发了图片：需要人工查看（暂未接图片理解）",
    "error": "读取 / 处理失败",
}

HANDLED_FIELDS = (
    "conversation_id", "contact", "question", "intent", "confidence",
    "needs_human", "handoff_reason", "reply", "review_pass", "review_issues",
    "latency_s", "suggestion_id",
)


def _trim_handled(res: dict) -> dict:
    out = {}
    for k in HANDLED_FIELDS:
        if k in res:
            out[k] = res[k]
    return out


def run_once(tree_path: str | Path, state_path: str | Path | None = None,
             mapping_path: str | Path | None = None) -> dict:
    """处理一次导出的控件树，更新状态文件并返回状态 dict。"""
    prev = web_state.load_state(state_path)
    state: dict = dict(prev or {})
    state.update({
        "heartbeat": time.time(),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "ok": True,
        "error": "",
    })
    state.setdefault("processed", {})
    state.setdefault("handled", None)

    try:
        raw = json.loads(Path(tree_path).read_text(encoding="utf-8"))
        if not raw.get("ok"):
            raise RuntimeError(str(raw.get("error") or "edge_dump 失败"))
        nodes = raw.get("nodes") or []
        parsed = parse_web_chat(nodes)
        mapping = web_state.load_mapping(mapping_path)
        product_id, source = web_state.resolve_product(parsed, mapping)

        contact = parsed["contact"]
        pending = parsed["pending_texts"]
        pending_msgs = [m for m in parsed["messages"]
                        if m["speaker"] == "other" and m["text"] in pending]
        state.update({
            "window": {"hwnd": raw.get("hwnd"), "title": raw.get("title", "")},
            "contact": contact,
            "contact_display": parsed.get("contact_display") or contact,
            "item": parsed.get("item") or {},
            "product_id": product_id,
            "mapping_source": source,
            "messages": parsed["messages"][-25:],
            "pending_texts": pending,
            "pending_text": parsed.get("pending_text", ""),
            "signature": parsed.get("signature", ""),
            "last_contact_text": parsed.get("last_contact_text", ""),
        })

        processed = state.get("processed") or {}
        action = "waiting"

        if not contact or contact in NOTICE_CONTACTS:
            action = "skipped_notice"
        elif not pending:
            # 对方的消息已经处理完（或我方已回复）→ 清掉该联系人的去重标记，
            # 将来同样的文字再出现会被当作新消息。
            processed.pop(contact, None)
            action = "waiting"
        elif processed.get(contact) == parsed.get("signature"):
            action = "processed_before"
        elif any(m.get("kind") == "image" for m in pending_msgs):
            action = "image_pending"
        elif not product_id or not db.get_product(product_id):
            action = "unmapped"
        else:
            conv_id = web_state.conversation_id_for(contact)
            conv = db.get_or_create_conversation(
                conv_id, "xianyu:" + contact, contact, product_id)
            if (conv.get("product_id") or "") != product_id:
                db.set_conversation_product(conv_id, product_id)
            text = "\n".join(pending)
            res = handle_buyer_message(conv_id, text)
            processed[contact] = parsed.get("signature", "")
            handled = _trim_handled(res)
            handled.update({
                "conversation_id": conv_id, "contact": contact, "question": text,
                "at": state["updated_at"],
            })
            state["handled"] = handled
            action = "processed"

        state["processed"] = processed
        state["action"] = action
        state["action_text"] = ACTION_TEXT.get(action, action)
        state["ok"] = action != "error"
    except Exception as e:  # 保留上一次成功的快照信息，但标明这次失败
        state["ok"] = False
        state["action"] = "error"
        state["error"] = f"{type(e).__name__}: {e}"
        state["action_text"] = ACTION_TEXT["error"]
        state["trace"] = traceback.format_exc(limit=3)[-800:]

    web_state.save_state(state, state_path)
    return state


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="闲鱼网页端监听 ingestion（单次）")
    ap.add_argument("--tree", required=True, help="edge_dump.ps1 导出的控件树 JSON")
    ap.add_argument("--state", default=None, help="状态文件（默认 data/web_watch_state.json）")
    ap.add_argument("--mapping", default=None, help="映射文件（默认 data/web_mapping.json）")
    args = ap.parse_args(argv)
    state = run_once(args.tree, args.state, args.mapping)
    print(json.dumps({
        "ok": state.get("ok"), "action": state.get("action"),
        "contact": state.get("contact"), "pending": state.get("pending_texts"),
        "product_id": state.get("product_id"),
        "error": state.get("error", ""),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
