# -*- coding: utf-8 -*-
"""M2 · 意图识别：9 类意图 + confidence + order_no（DeepSeek JSON）。"""
from __future__ import annotations

import re

from . import llm

INTENTS = ["price_ask", "detail", "bargain", "shipping", "order",
           "after_sales", "image", "chitchat", "other"]

SYSTEM = """你是闲鱼个人卖家的客服意图识别器。看【买家消息】+ 上下文，判断意图。

意图只能取这 9 个：
- price_ask：问价格 / 多少钱 / 怎么卖
- detail：问商品细节（成色、颜色、规格、配件、续航、真假、能不能…功能）
- bargain：议价 / 砍价 / 出价 / 要优惠
- shipping：问发货、快递、包邮、多久能到
- order：查订单状态、订单号、物流到哪了、催发货
- after_sales：退换货、退款、质量问题、投诉、售后
- image：说要发图、发截图、让你看图片
- chitchat：打招呼、在吗、谢谢
- other：其它（闲聊、无关问题）

只输出 JSON：
{"intent": "price_ask", "confidence": 0.95, "order_no": null}

confidence 是你对判断的把握（0~1）。如果买家提到订单号就填到 order_no，没有就 null。"""

_ORDER_RE = re.compile(r"\b[A-Za-z]{2}\d{6,}\b")


def classify(question: str, product_title: str = "", history: str = "") -> dict:
    """返回 {intent, confidence, order_no, usage}。"""
    user = (
        f"【商品标题】{product_title or '（未知）'}\n"
        f"【最近对话】{history or '（无）'}\n"
        f"【买家消息】{question}"
    )
    try:
        data, usage = llm.json_chat(
            [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            temperature=0.0,
        )
    except Exception as e:  # 识别失败：当 other，置信度低
        return {"intent": "other", "confidence": 0.0, "order_no": None,
                "usage": {}, "error": str(e)[:200]}

    intent = str(data.get("intent") or "other").strip()
    if intent not in INTENTS:
        intent = "other"
    try:
        confidence = float(data.get("confidence", 0.5))
    except Exception:
        confidence = 0.5
    confidence = max(0.0, min(1.0, confidence))

    order_no = data.get("order_no")
    order_no = order_no.strip() if isinstance(order_no, str) and order_no.strip() else None
    if not order_no:
        m = _ORDER_RE.search(question)
        if m:
            order_no = m.group(0).upper()

    return {"intent": intent, "confidence": confidence, "order_no": order_no, "usage": usage}
