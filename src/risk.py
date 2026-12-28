# -*- coding: utf-8 -*-
"""M3 · 风险词 / 负面情绪检测（用于触发人工接管）。"""
from __future__ import annotations

NEGATIVE_WORDS = ("投诉", "骗子", "骗人", "假货", "欺诈", "差评", "举报", "报警",
                  "起诉", "消协", "工商", "垃圾", "恶心", "无良", "退钱")


def risk_flags(text: str) -> list[str]:
    t = text or ""
    return [w for w in NEGATIVE_WORDS if w in t]
