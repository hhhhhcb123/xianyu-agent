# -*- coding: utf-8 -*-
"""M3 · 图片理解：调用 OpenAI 兼容的 VLM 接口，输出 caption / 文字 / issue / 置信度。

没配 VISION_API_KEY → 返回 ok=False（pipeline 会转人工）。
"""
from __future__ import annotations

import base64
import json
import mimetypes
import re
from pathlib import Path

import requests

from .config import VISION_API_KEY, VISION_BASE_URL, VISION_MODEL

VISION_SYSTEM = """你是闲鱼客服的图片理解助手。看买家发来的图片，用 JSON 返回：
{"caption": "一句话描述", "extracted_text": "图片里的文字（没有就空字符串）",
 "issue": "无 / 划痕 / 碎裂 / 破损 / 其他（没有明显问题就填 无）", "confidence": 0到1}
只输出 JSON。"""


def _image_url(image_path: str) -> str:
    p = str(image_path)
    if p.startswith(("http://", "https://")):
        return p
    path = Path(p)
    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def analyze_image(image_path: str, question: str = "") -> dict:
    """返回 {ok, caption, extracted_text, issue, confidence, provider, error?}"""
    if not VISION_API_KEY:
        return {"ok": False, "error": "未配置 VISION_API_KEY", "provider": "none", "confidence": 0.0}
    try:
        content = [
            {"type": "text", "text": question or "请描述这张图片"},
            {"type": "image_url", "image_url": {"url": _image_url(image_path)}},
        ]
        r = requests.post(
            f"{VISION_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {VISION_API_KEY}", "Content-Type": "application/json"},
            json={"model": VISION_MODEL,
                  "messages": [{"role": "system", "content": VISION_SYSTEM},
                               {"role": "user", "content": content}],
                  "temperature": 0.1},
            timeout=120,
        )
        r.raise_for_status()
        msg = (r.json().get("choices") or [{}])[0].get("message", {}).get("content") or ""
        if isinstance(msg, list):
            msg = "".join(x.get("text", "") for x in msg if isinstance(x, dict))
        try:
            d = json.loads(msg)
        except Exception:
            m = re.search(r"\{.*\}", msg, re.S)
            d = json.loads(m.group(0)) if m else {}
        return {
            "ok": True,
            "caption": str(d.get("caption") or ""),
            "extracted_text": str(d.get("extracted_text") or ""),
            "issue": str(d.get("issue") or "无"),
            "confidence": float(d.get("confidence") or 0.0),
            "provider": VISION_MODEL,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)[:200], "provider": VISION_MODEL, "confidence": 0.0}
