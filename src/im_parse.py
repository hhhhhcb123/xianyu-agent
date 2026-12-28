# -*- coding: utf-8 -*-
"""把「闲鱼客服-IM聊天」窗口截图的 OCR 行解析成：联系人 + 消息（buyer / seller / system）。

依据坐标（1638×1003 的窗口截图）：
  - 聊天区：x 在 0.25w ~ 0.74w 之间
  - 联系人名：顶部 y < 0.12h 的最靠上一行
  - 消息区：y 0.22h ~ 0.78h
  - 居中（xc ≈ 0.505w）且短 → system（时间、系统提示）
  - 靠左 xc < 0.55w → buyer；靠右 → seller

用法：
    python -m src.im_parse <screenshot.png>
"""
from __future__ import annotations

import json
import sys

# 界面按钮 / 标签（不是聊天内容）
UI_NOISE = {
    "未生效", "未启用", "发送", "客服", "快捷回复", "商品", "订单", "客户", "闲鱼号",
    "免拼发货", "智能回复", "刷新", "C刷新", "在线", "搜索", "首页", "工作台", "店铺",
    "营销", "推广", "会员", "设置", "反馈", "消息", "全部", "已发货", "退款中",
}


def _bbox(d: dict):
    xs = [p[0] for p in d.get("box") or []]
    ys = [p[1] for p in d.get("box") or []]
    if not xs or not ys:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def parse_chat(lines: list[dict], width: int = 1638, height: int = 1003) -> dict:
    """OCR 行 → {contact, messages:[{speaker,text}], last_buyer_text}。"""
    items = []
    for d in lines or []:
        text = (d.get("text") or "").strip()
        bb = _bbox(d)
        if not text or not bb:
            continue
        x0, y0, x1, y1 = bb
        xc, yc = (x0 + x1) / 2, (y0 + y1) / 2
        if xc < 0.25 * width or xc > 0.74 * width:
            continue
        items.append({"text": text, "xc": xc, "yc": yc, "y0": y0})

    # 联系人名：顶部 y<0.12h 的最靠上、不是 UI 噪声的一行
    head = [it for it in items
            if it["yc"] < 0.12 * height and it["text"] not in UI_NOISE
            and len(it["text"]) >= 4]   # 过滤 OCR 的噪声（「?」「六」等单字）
    contact = min(head, key=lambda x: x["yc"])["text"] if head else ""

    # 消息区
    ms = [it for it in items
          if 0.22 * height <= it["yc"] <= 0.78 * height and it["text"] not in UI_NOISE]
    ms.sort(key=lambda x: (x["yc"], x["xc"]))

    merged = []
    for it in ms:
        if len(it["text"]) <= 30 and abs(it["xc"] - 0.505 * width) < 0.055 * width:
            speaker = "system"
        elif it["xc"] < 0.55 * width:
            speaker = "buyer"
        else:
            speaker = "seller"
        # 同一说话人的连续多行 → 合并成一个气泡
        if (merged and merged[-1]["speaker"] == speaker and speaker != "system"
                and it["yc"] - merged[-1]["_yc"] < 42):
            merged[-1]["text"] += " " + it["text"]
            merged[-1]["_yc"] = it["yc"]
        else:
            merged.append({"speaker": speaker, "text": it["text"], "_yc": it["yc"]})

    for m in merged:
        m.pop("_yc", None)

    buyers = [m["text"] for m in merged if m["speaker"] == "buyer"]
    return {"contact": contact, "messages": merged,
            "last_buyer_text": buyers[-1] if buyers else ""}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: python -m src.im_parse <screenshot.png>")
        raise SystemExit(0)
    from .im_ocr import ocr_lines
    lines = ocr_lines(sys.argv[1])
    parsed = parse_chat(lines)
    print(json.dumps(parsed, ensure_ascii=False, indent=2))
