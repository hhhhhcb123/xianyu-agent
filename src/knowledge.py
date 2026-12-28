# -*- coding: utf-8 -*-
"""M1 知识底座：商品卡 + FAQ 检索（字符 bigram 相似度，纯标准库）。

M1 不依赖向量库：先跑通「商品资料 + FAQ → 检索 → 给模型当依据」。
"""
from __future__ import annotations

import re

from . import db

_PUNCT = re.compile(r"[\s，。,.?？!！、;；:：'\"“”‘’()（）\[\]【】<>《》—\-_/]+")


def _norm(s: str) -> str:
    return _PUNCT.sub("", str(s or "").lower())


def _grams(s: str) -> set[str]:
    s = _norm(s)
    if not s:
        return set()
    if len(s) == 1:
        return {s}
    return {s[i:i + 2] for i in range(len(s) - 1)}


def product_card(p: dict) -> str:
    """把商品字段拼成给模型看的「资料卡」。"""
    return (
        f"商品编号：{p['id']}\n"
        f"标题：{p['title']}\n"
        f"价格：¥{p['price']:g}（卖家可接受的最低价：¥{p['floor_price']:g}）\n"
        f"成色：{p['condition']}\n"
        f"规格：{p['specs']}\n"
        f"发货：{p['shipping']}\n"
        f"售后：{p['after_sale']}\n"
        f"状态：{p['status']}"
    )


def search_faqs(product_id: str, query: str, k: int = 3):
    """在「该商品专属 FAQ + 通用 FAQ」里找最相关的 k 条。"""
    qg = _grams(query)
    if not qg:
        return []
    scored = []
    for r in db.list_faqs(product_id):
        text = f"{r['question']} {r['answer']}"
        g = _grams(text)
        inter = len(qg & g)
        if inter < min(2, len(qg)):
            continue
        score = inter / len(qg) + 0.15 * inter / max(1, len(g))
        scored.append((score, r))
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    out = []
    for score, r in scored[:k]:
        item = dict(r)
        item["score"] = round(score, 3)
        out.append(item)
    return out


def build_context(product_id: str, query: str, k: int = 3):
    """返回 (给模型的资料文本, 命中的 FAQ 列表)。"""
    p = db.get_product(product_id)
    if not p:
        return f"（没有找到商品 {product_id}）", []
    hits = search_faqs(product_id, query, k)
    parts = ["【商品资料】", product_card(p)]
    if hits:
        parts.append("\n【相关问答】")
        for i, h in enumerate(hits, 1):
            parts.append(f"[{i}] 问：{h['question']}\n    答：{h['answer']}")
    return "\n".join(parts), hits
