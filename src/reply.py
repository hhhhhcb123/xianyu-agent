# -*- coding: utf-8 -*-
"""M2 · 回复生成：按意图选路由 prompt（不是所有问题共用一套 prompt）。"""
from __future__ import annotations

from . import llm

BASE = """你是闲鱼个人卖家的客服助手。回答必须只依据【资料】，不要用资料之外的知识或常识推断。
资料里没有直接写明的 → 直接说「资料里没写，建议直接问卖家」。
不讨价还价、不承诺退款/退货/正品保证/发票等资料里没有的事。
回答 1~2 句，口语化，像闲鱼卖家在回消息；不要提“资料”“知识库”。"""

ROUTES = {
    "price_ask": "买家在问价格：直接报【商品资料】里的价格（可顺带一句包邮/成色）。不主动降价。",
    "detail": "买家在问商品细节：用【商品资料】/【相关问答】里的成色、规格、配件等回答。",
    "shipping": "买家在问发货/快递/包邮：用【商品资料】里的发货说明回答。",
    "order": "买家在问订单/物流：只依据【订单】回答；没给订单号就请买家提供订单号。",
    "chitchat": "买家在打招呼/客套：简短礼貌回应，可以引导问商品。",
    "other": "其它问题：只依据资料；没有就说明没写并建议直接问卖家。",
}


def generate_reply(intent: str, question: str, context: str) -> str:
    route = ROUTES.get(intent, ROUTES["other"])
    messages = [
        {"role": "system", "content": BASE + "\n\n" + route},
        {"role": "user", "content": f"【资料开始】\n{context}\n【资料结束】\n\n【买家问题】\n{question}"},
    ]
    content, _ = llm.chat(messages, temperature=0.2)
    return (content or "").strip()
