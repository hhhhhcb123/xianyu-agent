# -*- coding: utf-8 -*-
"""闲鱼网页端（Microsoft Edge）聊天读取：UIA 控件树 → 联系人 / 商品链接 / 消息。

为什么走网页：桌面「闲鱼客服-IM聊天」是 Electron，无障碍树读不到；网页版在 Edge 里
可以通过 Windows UI Automation 读到完整内容（比 OCR 更快、更准）。

读取端用 tools/edge_dump.ps1（.NET UIAutomationClient）导出控件树 JSON，
本模块只做解析；解析规则依据 2026-12 实测的闲鱼网页端 DOM 结构：

  - 聊天面板：包含「请输入消息…」输入框的那块右侧区域
  - 联系人：聊天面板顶部第一个非空 Text（后面紧跟 「(」「别***6」「)」）
  - 商品：面板顶部指向 /item?id=… 的 Hyperlink（href 为 ValuePattern）
  - 消息：面板内 List 下的 ListItem；靠直接子节点顺序判断方向
        [Image, Group]  → 对方（左侧，头像在前）  -> speaker = "other"
        [Group, Image]  → 我方（右侧，气泡在前）  -> speaker = "self"
        无 Image / 文本段多于 1 段（系统提示、订单卡片） -> "system"
    文本节点里排除「已读 / 未读」这类回执。

用法：
    python -m src.im_web              # 读取当前打开的闲鱼聊天
    python -m src.im_web --json       # 输出完整 JSON
    from src.im_web import read_web_chat
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DUMP_SCRIPT = ROOT / "tools" / "edge_dump.ps1"

READ_RECEIPTS = {"已读", "未读"}
NOTICE_CONTACTS = {"通知消息"}


# --------------------------------------------------------------------------- #
# 找窗口
# --------------------------------------------------------------------------- #
def find_edge_window(keyword: str = "闲鱼") -> int:
    """枚举可见顶层窗口，找出 Edge 里打开着闲鱼聊天页的那个窗口句柄。"""
    if os.name != "nt":
        return 0
    user32 = ctypes.windll.user32
    found: list[int] = []
    PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if not n:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value
        if keyword in title and ("Edge" in title or "Microsoft" in title):
            found.append(int(hwnd))
        return True

    user32.EnumWindows(PROC(_cb), 0)
    return found[0] if found else 0


# --------------------------------------------------------------------------- #
# 读取控件树（PowerShell + .NET UIAutomationClient）
# --------------------------------------------------------------------------- #
def dump_edge_tree(hwnd: int = 0, timeout: int = 30) -> dict:
    """调用 tools/edge_dump.ps1，返回 {ok,title,hwnd,nodes:[{d,t,n,v,x,y,w,h}]}。"""
    if not DUMP_SCRIPT.exists():
        raise FileNotFoundError(f"缺少读取脚本：{DUMP_SCRIPT}")
    if not hwnd:
        hwnd = find_edge_window()
    if not hwnd:
        raise RuntimeError("没有找到打开闲鱼聊天页的 Edge 窗口（请先在 Edge 打开 www.goofish.com/im）")

    fd, out_path = tempfile.mkstemp(prefix="xianyu_edge_", suffix=".json")
    os.close(fd)
    try:
        cmd = [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(DUMP_SCRIPT),
            "-Hwnd", str(int(hwnd)),
            "-OutFile", out_path,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
        raw = ""
        try:
            raw = Path(out_path).read_text(encoding="utf-8")
        except OSError:
            raw = ""
        if not raw.strip():
            err = (proc.stderr or b"").decode("utf-8", "ignore")[:300]
            raise RuntimeError(f"edge_dump 没有输出（rc={proc.returncode}）：{err}")
        data = json.loads(raw)
        if not data.get("ok"):
            raise RuntimeError(f"edge_dump 失败：{data.get('error')}")
        return data
    finally:
        try:
            os.unlink(out_path)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# 解析
# --------------------------------------------------------------------------- #
def _children(nodes: list[dict], i: int) -> tuple[list[int], int]:
    """返回节点 i 的直接子节点下标，以及子树结束位置。"""
    d = nodes[i]["d"]
    kids: list[int] = []
    j = i + 1
    while j < len(nodes) and nodes[j]["d"] > d:
        if nodes[j]["d"] == d + 1:
            kids.append(j)
        j += 1
    return kids, j


def _descendant_texts(nodes: list[dict], i: int) -> list[str]:
    d = nodes[i]["d"]
    out: list[str] = []
    j = i + 1
    while j < len(nodes) and nodes[j]["d"] > d:
        if nodes[j]["t"] == "Text" and (nodes[j].get("n") or "").strip():
            out.append(nodes[j]["n"])
        j += 1
    return out


def _find_panel(nodes: list[dict]) -> int | None:
    """找聊天面板：包含消息输入框的最大区域（文档根下面的那块）。"""
    edit_idx = None
    for i, n in enumerate(nodes):
        if n["t"] == "Edit":
            nm = n.get("n") or ""
            if "请输入消息" in nm or "Enter" in nm or "发送" in nm:
                edit_idx = i
                break
    if edit_idx is None:
        return None
    # 祖先链
    chain: list[int] = []
    for i in range(edit_idx + 1):
        d = nodes[i]["d"]
        while chain and nodes[chain[-1]]["d"] >= d:
            chain.pop()
        chain.append(i)
    doc = nodes[0]
    cands = [
        a for a in chain
        if nodes[a]["t"] in ("Group", "Pane", "Custom")
        and nodes[a]["w"] >= 0.4 * doc["w"]
        and nodes[a]["x"] >= doc["x"] + 0.15 * doc["w"]
    ]
    if cands:
        return min(cands, key=lambda a: nodes[a]["d"])
    return None


def parse_web_chat(nodes: list[dict]) -> dict:
    """控件树节点 → {contact, contact_display, item, messages, pending_texts, ...}。"""
    if not nodes:
        raise ValueError("控件树为空")
    if nodes[0]["t"] != "Document":
        for i, n in enumerate(nodes):
            if n["t"] == "Document":
                nodes = nodes[i:]
                break
    panel = _find_panel(nodes)
    if panel is None:
        raise ValueError("控件树里没有找到聊天面板（闲鱼聊天页是否已选中会话？）")

    kids, _ = _children(nodes, panel)
    direct_texts = [nodes[k] for k in kids
                    if nodes[k]["t"] == "Text" and (nodes[k].get("n") or "").strip()]
    contact = ""
    contact_display = ""
    if direct_texts:
        # 顶部第一段非空 Text 是联系人名（后面可能跟着 ( 别***6 ) 这种脱敏小段）
        first = direct_texts[0]
        contact = first["n"].strip()
        same_row = sorted(
            [t for t in direct_texts if abs((t.get("y") or 0) - (first.get("y") or 0)) <= 16],
            key=lambda t: t.get("x") or 0,
        )
        contact_display = "".join(t["n"].strip() for t in same_row)
        # 面板里可能还有别处 Text；只信紧贴联系人 x 范围的那几段
        x0 = first.get("x") or 0
        contact_display = "".join(
            t["n"].strip() for t in same_row
            if (t.get("x") or 0) >= x0 - 2 and (t.get("x") or 0) <= x0 + 400
        )

    # 商品链接（指向 /item?id=… 的 Hyperlink）
    item = {"id": "", "url": "", "price_text": ""}
    for k in kids:
        n = nodes[k]
        if n["t"] == "Hyperlink" and "/item?" in (n.get("v") or ""):
            url = n["v"]
            m = re.search(r"[?&]id=(\d+)", url)
            item = {"id": m.group(1) if m else "", "url": url,
                    "price_text": (n.get("n") or "").strip()}
            break

    # 消息
    messages: list[dict] = []
    for k in kids:
        if nodes[k]["t"] != "List":
            continue
        # 这个 List 里的全部 ListItem（按文档顺序 = 时间从旧到新）
        j = k + 1
        d_list = nodes[k]["d"]
        while j < len(nodes) and nodes[j]["d"] > d_list:
            n = nodes[j]
            if n["t"] == "ListItem":
                ckids, _ = _children(nodes, j)
                ctypes_ = [nodes[c]["t"] for c in ckids]
                texts = _descendant_texts(nodes, j)
                content = [t.strip() for t in texts if t.strip() not in READ_RECEIPTS]
                has_img = "Image" in ctypes_
                speaker = "system"
                if len(content) == 1 and has_img:
                    if ctypes_ and ctypes_[0] == "Image":
                        speaker = "other"          # 左侧：对方（联系人）
                    elif ctypes_ and ctypes_[0] == "Group":
                        speaker = "self"           # 右侧：我方
                text = content[0] if len(content) == 1 else " ".join(content)
                kind = "text"
                if speaker != "system":
                    if text in ("图片", "[图片]"):
                        kind = "image"
                    elif "https://" in text and text.startswith("视频教程"):
                        kind = "link"
                messages.append({
                    "speaker": speaker, "text": text.strip(), "kind": kind,
                    "read": ("已读" in texts),
                })
            j += 1

    # 末尾连续未回复的对方消息（遇到我方消息就停）
    pending: list[str] = []
    for m in reversed(messages):
        if m["speaker"] == "system":
            continue
        if m["speaker"] == "self":
            break
        pending.append(m["text"])
    pending.reverse()

    last_contact = next((m["text"] for m in reversed(messages) if m["speaker"] == "other"), "")
    last_any = messages[-1] if messages else None
    sig_src = json.dumps({"contact": contact, "pending": pending}, ensure_ascii=False)
    return {
        "contact": contact,
        "contact_display": contact_display or contact,
        "item": item,
        "messages": messages,
        "pending_texts": pending,
        "pending_text": "\n".join(pending),
        "last_contact_text": last_contact,
        "last_message": last_any,
        "signature": hashlib.md5(sig_src.encode("utf-8")).hexdigest(),
    }


def read_web_chat(hwnd: int = 0, timeout: int = 30) -> dict:
    """读取当前闲鱼网页端聊天并解析。抛异常时调用方决定重试/提示。"""
    dump = dump_edge_tree(hwnd=hwnd, timeout=timeout)
    parsed = parse_web_chat(dump["nodes"])
    parsed["window"] = {"hwnd": dump.get("hwnd"), "title": dump.get("title", ""),
                        "nodes": dump.get("count", len(dump["nodes"]))}
    return parsed


if __name__ == "__main__":
    data = read_web_chat()
    if "--json" in sys.argv:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("窗口：", data["window"]["title"])
        print("联系人：", data["contact_display"], "|", data["contact"])
        it = data["item"]
        print("商品：", it.get("id") or "—", "|", it.get("price_text") or "—")
        print("消息：")
        for m in data["messages"]:
            print(f"  [{m['speaker']:6}] {m['text'][:80]}")
        print("待处理（对方未回复）：", data["pending_texts"])
