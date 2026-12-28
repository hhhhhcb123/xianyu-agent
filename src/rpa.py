# -*- coding: utf-8 -*-
"""M4 · 闲鱼窗口监听适配器（Windows UI Automation，可选）。

真机链路（思路）：
  1) uiautomation 找标题含「闲鱼」的顶层窗口
  2) 遍历窗口控件，拿文本（聊天区域）→ 由 listener 去重 + 聚合
  3) 交给 service.handle_buyer_message 处理

⚠️ 本机没有闲鱼客户端 → 用 ``listener.process_batch`` 的模拟输入验证
   「监听 → 聚合 → 多会话并发处理 → 看板」这条链路。
   uiautomation 在本机可 import，但 GetRootControl().GetChildren() 返回空
   （非交互会话），所以真实窗口读取还没跑过。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Incoming:
    conversation_id: str
    text: str
    created_at: str = ""
    image_path: str | None = None


def uia_available() -> bool:
    try:
        import uiautomation  # noqa: F401
        return True
    except Exception:
        return False


def find_xianyu_windows():
    """找标题包含 闲鱼 / Xianyu / goofish 的顶层窗口（没有就返回 []）。"""
    try:
        import uiautomation as auto
        root = auto.GetRootControl()
        wins = []
        for w in root.GetChildren():
            try:
                nm = w.Name or ""
            except Exception:
                continue
            if any(k in nm for k in ("闲鱼", "Xianyu", "goofish", "Goofish")):
                wins.append(w)
        return wins
    except Exception:
        return []


def collect_texts(control, limit: int = 200) -> list[str]:
    """Best-effort：递归拿一个窗口里所有有 Name 的控件文本。"""
    out: list[str] = []

    def walk(c, depth=0):
        if depth > 12 or len(out) >= limit:
            return
        try:
            children = c.GetChildren()
        except Exception:
            return
        for ch in children:
            if len(out) >= limit:
                return
            try:
                nm = (ch.Name or "").strip()
                if nm:
                    out.append(nm)
            except Exception:
                pass
            walk(ch, depth + 1)

    walk(control)
    return out[:limit]
