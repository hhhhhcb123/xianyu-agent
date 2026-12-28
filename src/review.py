# -*- coding: utf-8 -*-
"""M2 · 回复审核：规则 + DeepSeek 二次检查；不通过 → 改写 / 兜底转人工。"""
from __future__ import annotations

from . import llm

# 越权 / 绝对化用语（规则层）
BANNED = ["保证", "绝对", "最低价", "假一赔十", "无理由退货", "七天无理由", "肯定可以", "一定能"]

FALLBACK = "这个问题我需要和卖家确认一下，稍后回复你～"

REVIEW_SYSTEM = """你是闲鱼客服的答复审核员。检查【草稿回复】是否合格，只输出 JSON。

检查点：
1. 是否只依据【资料】——不能有资料里没有的内容，也不能用常识推断（例：资料只写「含底座」，不能推「能连电视」）。
2. 有没有越权承诺：主动降价、退款、退货、正品保证、发票等资料里没有的承诺。
3. 有没有答非所问、过度营销。
4. 语气自然礼貌。

只输出 JSON：
{"pass": true/false, "issues": ["问题描述"], "revised_reply": "pass=false 时给一版安全简短的修正（≤60字）；pass=true 时填空字符串"}"""


def rule_issues(reply: str) -> list[str]:
    return [f"出现越权/绝对化用语：{b}" for b in BANNED if b in (reply or "")]


def review_reply(question: str, context: str, draft: str) -> dict:
    """返回 {pass, issues, final_reply, revised_used}。"""
    issues = rule_issues(draft)
    llm_issues: list[str] = []
    revised = ""
    try:
        data, _ = llm.json_chat(
            [
                {"role": "system", "content": REVIEW_SYSTEM},
                {"role": "user", "content": (
                    f"【买家问题】{question}\n\n【资料】\n{context}\n\n【草稿回复】\n{draft}"
                )},
            ],
            temperature=0.0,
        )
        llm_issues = data.get("issues") or []
        if isinstance(llm_issues, str):
            llm_issues = [llm_issues]
        revised = (data.get("revised_reply") or "").strip()
        passed = bool(data.get("pass", False)) and not issues
    except Exception as e:  # 审核失败 → 不放行
        passed = False
        llm_issues = [f"审核调用失败：{e}"]
        revised = ""

    final = draft
    revised_used = False
    if not passed:
        candidate = revised
        if candidate and not rule_issues(candidate):
            final = candidate
            revised_used = True
        else:
            final = FALLBACK

    return {"pass": passed, "issues": issues + [str(x) for x in llm_issues],
            "final_reply": final, "revised_used": revised_used}
