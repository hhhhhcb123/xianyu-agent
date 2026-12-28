# -*- coding: utf-8 -*-
"""网页监听的状态 / 商品映射文件读写（本地 JSON，运行期数据，不进仓库）。"""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

from .config import DATA_DIR

STATE_PATH = DATA_DIR / "web_watch_state.json"
MAPPING_PATH = DATA_DIR / "web_mapping.json"
MAPPING_EXAMPLE_PATH = DATA_DIR / "web_mapping.example.json"
SETTINGS_PATH = DATA_DIR / "web_settings.json"
SCAN_PATH = DATA_DIR / "web_scan_state.json"

DEFAULT_SETTINGS = {"auto_send": False, "max_conversations": 10}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_mapping(path: str | Path | None = None) -> dict:
    p = Path(path) if path else MAPPING_PATH
    m = {"default_product_id": "", "by_contact": {}, "by_item_id": {}}
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                m["default_product_id"] = str(raw.get("default_product_id") or "")
                m["by_contact"] = dict(raw.get("by_contact") or {})
                m["by_item_id"] = {str(k): v for k, v in (raw.get("by_item_id") or {}).items()}
        except Exception:
            pass
    return m


def save_mapping(m: dict, path: str | Path | None = None) -> None:
    p = Path(path) if path else MAPPING_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    clean = {
        "default_product_id": str(m.get("default_product_id") or ""),
        "by_contact": {str(k): v for k, v in (m.get("by_contact") or {}).items()},
        "by_item_id": {str(k): v for k, v in (m.get("by_item_id") or {}).items()},
    }
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def resolve_product(parsed: dict, mapping: dict) -> tuple[str, str]:
    """按 item_id → 联系人名 → 默认 的优先级找商品。返回 (product_id, 来源)。"""
    item = parsed.get("item") or {}
    iid = str(item.get("id") or "")
    by_item = mapping.get("by_item_id") or {}
    if iid and str(by_item.get(iid) or ""):
        return str(by_item[iid]), "by_item_id"
    contact = parsed.get("contact") or ""
    by_contact = mapping.get("by_contact") or {}
    if contact and str(by_contact.get(contact) or ""):
        return str(by_contact[contact]), "by_contact"
    default = str(mapping.get("default_product_id") or "")
    if default:
        return default, "default"
    return "", ""


def conversation_id_for(contact: str) -> str:
    """真实联系人的会话 id（稳定、唯一）：web-<md5 前 8 位>。"""
    return "web-" + hashlib.md5((contact or "").encode("utf-8")).hexdigest()[:8]


def load_state(path: str | Path | None = None) -> dict:
    p = Path(path) if path else STATE_PATH
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(state: dict, path: str | Path | None = None) -> None:
    p = Path(path) if path else STATE_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def load_settings(path: str | Path | None = None) -> dict:
    """网页监听设置：auto_send 默认 False（只出建议）。"""
    p = Path(path) if path else SETTINGS_PATH
    s = dict(DEFAULT_SETTINGS)
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                s["auto_send"] = bool(raw.get("auto_send", s["auto_send"]))
                try:
                    s["max_conversations"] = max(1, int(raw.get("max_conversations", s["max_conversations"])))
                except Exception:
                    pass
        except Exception:
            pass
    return s


def save_settings(settings: dict, path: str | Path | None = None) -> None:
    p = Path(path) if path else SETTINGS_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    clean = {
        "auto_send": bool(settings.get("auto_send", False)),
        "max_conversations": max(1, int(settings.get("max_conversations", 10) or 10)),
    }
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def load_scan(path: str | Path | None = None) -> dict:
    """多会话轮询进度（由 tools/web_watch.ps1 写入）。"""
    p = Path(path) if path else SCAN_PATH
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def heartbeat_ts() -> float:
    return time.time()
