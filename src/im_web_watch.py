# -*- coding: utf-8 -*-
"""网页监听 Ingestion：读取 tools/edge_dump.ps1 导出的控件树 JSON →
解析 → 去重 → 商品映射 → 调 pipeline → 落库 → 写 data/web_watch_state.json。

真正轮询 / 切换会话 / 自动发送由 PowerShell（tools/web_watch.ps1，Medium 完整性）
完成；本模块只做解析、AI 决策和落库（Python 在 Low 完整性下无法读 Edge 的 UIA）。

两种单次调用：
    python -m src.im_web_watch --tree .tmp_web/edge_latest.json
    python -m src.im_web_watch --record-send .tmp_web/send_result.json
"""
from __future__ import annotations

import argparse
import json
import time
import traceback
from pathlib import Path

from . import db
from .im_web import NOTICE_CONTACTS, parse_web_chat
from . import web_state

ACTION_TEXT = {
    "processed": "已生成 AI 建议（自动发送未开启，只出建议）",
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


def _auto_send_eligible(res: dict) -> bool:
    """只有 AI 判定可以自动回复、审核未失败、回复非空的消息才允许自动发送。"""
    return (not res.get("needs_human")) and (res.get("review_pass") is not False) \
        and bool((res.get("reply") or "").strip())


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
    state.setdefault("results", {})
    state.setdefault("handled", None)
    state.setdefault("sends", [])
    # 每次新的解析都清掉上一次未发送的指令，避免 PowerShell 拿到过期任务
    state["pending_send"] = None
    state["auto_send_enabled"] = False

    try:
        raw = json.loads(Path(tree_path).read_text(encoding="utf-8"))
        if not raw.get("ok"):
            raise RuntimeError(str(raw.get("error") or "edge_dump 失败"))
        nodes = raw.get("nodes") or []
        parsed = parse_web_chat(nodes)
        mapping = web_state.load_mapping(mapping_path)
        product_id, source = web_state.resolve_product(parsed, mapping)
        settings = web_state.load_settings()
        auto_on = bool(settings.get("auto_send"))
        state["auto_send_enabled"] = auto_on

        contact = parsed["contact"]
        pending = parsed["pending_texts"]
        signature = parsed.get("signature", "")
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
            "signature": signature,
            "last_contact_text": parsed.get("last_contact_text", ""),
        })

        processed = state.get("processed") or {}
        results = state.get("results") or {}
        action = "waiting"
        auto_message = ""

        if not contact or contact in NOTICE_CONTACTS:
            action = "skipped_notice"
        elif not pending:
            # 对方的消息已经处理完（或我方已回复）→ 清掉该联系人的去重标记，
            # 将来同样的文字再出现会被当作新消息。
            processed.pop(contact, None)
            action = "waiting"
        elif processed.get(contact) == signature:
            action = "processed_before"
        elif any(m.get("kind") == "image" for m in pending_msgs):
            action = "image_pending"
        elif not product_id or not db.get_product(product_id):
            action = "unmapped"
        else:
            # 延迟导入：只有真的需要 AI 时才加载 LangGraph / pipeline（轮询更快）
            from .service import handle_buyer_message
            conv_id = web_state.conversation_id_for(contact)
            conv = db.get_or_create_conversation(
                conv_id, "xianyu:" + contact, contact, product_id)
            if (conv.get("product_id") or "") != product_id:
                db.set_conversation_product(conv_id, product_id)
            text = "\n".join(pending)
            res = handle_buyer_message(conv_id, text)
            reply = (res.get("reply") or "").strip()
            processed[contact] = signature
            handled = _trim_handled(res)
            handled.update({
                "conversation_id": conv_id, "contact": contact, "question": text,
                "at": state["updated_at"], "sent": False,
            })
            state["handled"] = handled
            results[contact] = handled
            action = "processed"
            if auto_on and _auto_send_eligible(res):
                state["pending_send"] = {
                    "contact": contact,
                    "conversation_id": conv_id,
                    "signature": signature,
                    "suggestion_id": res.get("suggestion_id"),
                    "reply": reply,
                    "created_at": state["updated_at"],
                }
                auto_message = "已生成 AI 回复：自动发送已开启，等待发送"
            elif auto_on:
                auto_message = "已生成建议：需要人工接管或回复不完整，未自动发送"
            else:
                auto_message = ACTION_TEXT["processed"]

        state["processed"] = processed
        state["results"] = results
        state["action"] = action
        state["action_text"] = (auto_message or ACTION_TEXT["processed"]) \
            if action == "processed" else ACTION_TEXT.get(action, action)
        state["ok"] = action != "error"
    except Exception as e:  # 保留上一次成功的快照信息，但标明这次失败
        state["ok"] = False
        state["action"] = "error"
        state["error"] = f"{type(e).__name__}: {e}"
        state["action_text"] = ACTION_TEXT["error"]
        state["trace"] = traceback.format_exc(limit=3)[-800:]

    web_state.save_state(state, state_path)
    return state


def record_send(result_path: str | Path, state_path: str | Path | None = None) -> dict:
    """记录 PowerShell 自动发送的结果：成功则写 seller 消息 + auto_sent 事件。"""
    rec = json.loads(Path(result_path).read_text(encoding="utf-8"))
    state = web_state.load_state(state_path) or {}
    ps = state.get("pending_send") or {}
    contact = str(rec.get("contact") or ps.get("contact") or "")
    signature = str(rec.get("signature") or ps.get("signature") or "")
    conv_id = str(rec.get("conversation_id") or ps.get("conversation_id") or "")
    reply = str(rec.get("reply") or ps.get("reply") or "")
    sid = rec.get("suggestion_id", ps.get("suggestion_id"))
    ok = bool(rec.get("ok"))
    err = str(rec.get("error") or "")
    at = str(rec.get("at") or time.strftime("%Y-%m-%d %H:%M:%S"))

    last = {
        "contact": contact, "conversation_id": conv_id, "reply": reply,
        "ok": ok, "error": err, "at": at, "signature": signature,
        "invoked": bool(rec.get("invoked")), "input_cleared": bool(rec.get("input_cleared")),
        "button_enabled": bool(rec.get("button_enabled")),
    }

    if ok and conv_id:
        try:
            if db.get_conversation(conv_id):
                db.add_message(conv_id, "seller", reply)
                db.add_event(conv_id, "auto_sent", json.dumps({
                    "contact": contact, "reply": reply, "by": "web_auto_send",
                }, ensure_ascii=False))
                if sid:
                    db.set_suggestion_status(int(sid), "auto_sent")
            else:
                last["ok"] = False
                last["error"] = "conversation_not_in_db"
        except Exception as e:
            last["ok"] = False
            last["error"] = f"db_record_failed: {e}"
    elif conv_id and err not in ("auto_send_disabled",):
        try:
            db.add_event(conv_id, "auto_send_failed", json.dumps({
                "contact": contact, "error": err, "reply": reply,
                "invoked": bool(rec.get("invoked")),
                "input_cleared": bool(rec.get("input_cleared")),
            }, ensure_ascii=False))
            if sid:
                db.set_suggestion_status(int(sid), "send_failed")
        except Exception:
            pass

    state["last_send"] = last
    if last["ok"]:
        results = state.get("results") or {}
        h = results.get(contact) or {}
        if h:
            h["sent"] = True
            h["auto_sent_at"] = at
            results[contact] = h
            state["results"] = results
        if (state.get("handled") or {}).get("contact") == contact:
            state["handled"]["sent"] = True
            state["handled"]["auto_sent_at"] = at
        if (state.get("contact") or "") == contact:
            # 让页面立刻反映「已发出」；下一次读真实页面时会用真实消息覆盖
            state["pending_texts"] = []
            state["pending_text"] = ""
            msgs = list(state.get("messages") or [])
            if not (msgs and msgs[-1].get("speaker") == "self" and msgs[-1].get("text") == reply):
                msgs.append({"speaker": "self", "text": reply, "kind": "text",
                             "read": False, "provisional": True})
            state["messages"] = msgs[-25:]
            state["action_text"] = "已自动发送回复"

    sends = list(state.get("sends") or [])
    sends.append(last)
    state["sends"] = sends[-50:]
    state["pending_send"] = None
    web_state.save_state(state, state_path)
    return state


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="闲鱼网页端监听 ingestion（单次）")
    ap.add_argument("--tree", default=None, help="edge_dump.ps1 导出的控件树 JSON")
    ap.add_argument("--record-send", default=None, help="自动发送结果 JSON")
    ap.add_argument("--state", default=None, help="状态文件（默认 data/web_watch_state.json）")
    ap.add_argument("--mapping", default=None, help="映射文件（默认 data/web_mapping.json）")
    args = ap.parse_args(argv)
    if args.record_send:
        state = record_send(args.record_send, args.state)
        ls = state.get("last_send") or {}
        print(json.dumps({
            "ok": ls.get("ok"), "contact": ls.get("contact"),
            "error": ls.get("error", ""),
        }, ensure_ascii=False))
        return 0
    if not args.tree:
        ap.error("--tree is required (or use --record-send)")
    state = run_once(args.tree, args.state, args.mapping)
    print(json.dumps({
        "ok": state.get("ok"), "action": state.get("action"),
        "contact": state.get("contact"), "pending": state.get("pending_texts"),
        "product_id": state.get("product_id"),
        "auto_send": bool(state.get("auto_send_enabled")),
        "pending_send": bool(state.get("pending_send")),
        "error": state.get("error", ""),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
