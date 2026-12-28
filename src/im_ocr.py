# -*- coding: utf-8 -*-
"""闲鱼客服-IM聊天 · 窗口截图 OCR 读取（M4 真机扩展）。

用法：
    python -m src.im_ocr <screenshot.png>

说明：IM 客户端是 Electron，无障碍树读不到控件；改用 cua 截图 + RapidOCR。
依赖见 requirements-ocr.txt（rapidocr_onnxruntime + 3 个 wheel 依赖）。
第一次加载模型约 10-15 秒；同一进程里复用 engine。
"""
from __future__ import annotations

import sys

_ENGINE = None


def get_engine():
    global _ENGINE
    if _ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _ENGINE = RapidOCR()
    return _ENGINE


def ocr_lines(image_path: str) -> list[dict]:
    """返回 [{text, score, box}]；box 为 [[x,y] * 4]。"""
    res, _elapse = get_engine()(image_path)
    out = []
    for item in res or []:
        box, text, score = item[0], item[1], item[2]
        try:
            b = [[float(p[0]), float(p[1])] for p in box]
        except Exception:
            b = []
        out.append({"text": str(text), "score": float(score), "box": b})
    return out


def read_text(image_path: str) -> str:
    """把 OCR 的所有行按顺序用换行拼起来。"""
    return "\n".join(d["text"] for d in ocr_lines(image_path))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: python -m src.im_ocr <screenshot.png>")
        raise SystemExit(0)
    lines = ocr_lines(sys.argv[1])
    print(f"ocr lines: {len(lines)}")
    for d in lines:
        print(f"{d['score']:.2f}  {d['text']}")
