# -*- coding: utf-8 -*-
"""DeepSeek 调用（OpenAI 兼容 /chat/completions）。"""
from __future__ import annotations

import json
import re

import requests

from .config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL


def chat(messages: list[dict], temperature: float = 0.2, json_mode: bool = False,
         timeout: int = 120) -> tuple[str, dict]:
    if not DEEPSEEK_API_KEY:
        raise RuntimeError("没有配置 DEEPSEEK_API_KEY（在 xianyu-agent/.env 里）")
    payload = {"model": DEEPSEEK_MODEL, "messages": messages, "temperature": temperature}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    r = requests.post(
        f"{DEEPSEEK_BASE_URL}/chat/completions",
        headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"},
        json=payload,
        timeout=timeout,
    )
    r.raise_for_status()
    j = r.json()
    return j["choices"][0]["message"]["content"], (j.get("usage") or {})


def json_chat(messages: list[dict], temperature: float = 0.1) -> tuple[dict, dict]:
    """要求模型输出 JSON，解析失败时尽量从文本中提取 JSON。"""
    text, usage = chat(messages, temperature=temperature, json_mode=True)
    try:
        return json.loads(text), usage
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0)), usage
            except Exception:
                pass
        raise ValueError(f"无法解析模型 JSON：{text[:200]}")
