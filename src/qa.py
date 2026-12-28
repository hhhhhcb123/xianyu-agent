# -*- coding: utf-8 -*-
"""M1 知识问答：商品卡 + FAQ 检索 → DeepSeek 生成有依据的回答。"""
from __future__ import annotations

from . import llm
from .knowledge import build_context

SYSTEM = """你是闲鱼个人卖家的客服知识助手。
只能依据【资料】回答买家的提问，不要使用资料以外的信息。

规则：
1. 资料里有答案：用 1~2 句口语化的话直接回答，带上关键数字。
2. 资料里没写：直接说「资料里没写，建议直接问卖家」，不要猜测、不要编造。
3. 不要用常识去推断资料没写明的事（例如：资料只写「含底座」，没写能不能连电视 → 要按「资料里没写」处理）。
4. 不要承诺资料里没有的事（降价、退款、正品保证、发票等）。
5. 回答简短自然，像卖家在闲鱼上回消息。"""


def answer(product_id: str, question: str, temperature: float = 0.1) -> dict:
    """返回 {answer, faq_hits, usage}。"""
    context, hits = build_context(product_id, question)
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"【资料】\n{context}\n\n【买家问题】\n{question}"},
    ]
    content, usage = llm.chat(messages, temperature=temperature)
    return {"answer": (content or "").strip(), "faq_hits": hits, "usage": usage}


if __name__ == "__main__":
    import sys

    if len(sys.argv) >= 3:
        res = answer(sys.argv[1], sys.argv[2])
        print(res["answer"])
        print("--- sources ---")
        for h in res["faq_hits"]:
            print(f"[{h['score']}] {h['question']} → {h['answer']}")
    else:
        print('usage: python -m src.qa P001 "多少钱？"')
