# -*- coding: utf-8 -*-
"""单账号登录：本地用 PBKDF2-SHA256 哈希保存；云端可用环境变量 / Secrets 配置账号。

首次打开 Streamlit 页面时，会在 data/auth.json 不存在的情况下显示「创建管理员账号」。
如需重置密码：删除 data/auth.json，重新打开页面再设置即可。
如果设置了 APP_USERNAME + APP_PASSWORD（或 APP_PASSWORD_HASH），则优先使用环境变量账号。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime
from pathlib import Path

from .config import DATA_DIR

AUTH_PATH = DATA_DIR / "auth.json"
PBKDF2_ITERATIONS = 310_000
MIN_PASSWORD_LEN = 8
MAX_PASSWORD_LEN = 128


def _hash_password(password: str, salt: bytes | None = None,
                   iterations: int = PBKDF2_ITERATIONS) -> str:
    if salt is None:
        salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """校验明文密码与存储的哈希串。"""
    try:
        algo, iters, salt_hex, hash_hex = str(stored).split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"),
                                 bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk, bytes.fromhex(hash_hex))
    except Exception:
        return False


def _path(path: str | Path | None = None) -> Path:
    return Path(path) if path else AUTH_PATH


def _env_credentials() -> dict:
    username = (os.getenv("APP_USERNAME") or "").strip()
    password_hash = (os.getenv("APP_PASSWORD_HASH") or "").strip()
    password = os.getenv("APP_PASSWORD") or ""
    if username and (password_hash or password):
        return {"username": username, "password_hash": password_hash, "password": password}
    return {}


def _load(path: str | Path | None = None) -> dict:
    p = _path(path)
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        return {
            "username": str(raw.get("username") or ""),
            "password_hash": str(raw.get("password_hash") or ""),
            "updated_at": str(raw.get("updated_at") or ""),
        }
    except Exception:
        return {}


def is_configured(path: str | Path | None = None) -> bool:
    if _env_credentials():
        return True
    a = _load(path)
    return bool(a.get("username") and a.get("password_hash"))


def get_username(path: str | Path | None = None) -> str:
    env = _env_credentials()
    if env:
        return str(env.get("username") or "")
    return str(_load(path).get("username") or "")


def create_account(username: str, password: str, confirm: str | None = None,
                   path: str | Path | None = None) -> tuple[bool, str]:
    """首次创建管理员账号；已存在账号时拒绝覆盖。"""
    if _env_credentials():
        return False, "当前账号由环境变量/平台 Secrets 管理（APP_USERNAME / APP_PASSWORD），无需在页面创建。"
    username = (username or "").strip()
    if len(username) < 2 or len(username) > 32:
        return False, "用户名长度需为 2~32 个字符。"
    if any(ch.isspace() for ch in username):
        return False, "用户名不能包含空格。"
    if len(password or "") < MIN_PASSWORD_LEN:
        return False, f"密码至少 {MIN_PASSWORD_LEN} 位。"
    if len(password or "") > MAX_PASSWORD_LEN:
        return False, f"密码不能超过 {MAX_PASSWORD_LEN} 位。"
    if confirm is not None and password != confirm:
        return False, "两次输入的密码不一致。"
    if is_configured(path):
        return False, "已存在管理员账号。如需重置，请删除 data/auth.json 后重新设置。"

    p = _path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "username": username,
        "password_hash": _hash_password(password or ""),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    return True, "管理员账号已创建。"


def verify(username: str, password: str, path: str | Path | None = None) -> bool:
    env = _env_credentials()
    if env:
        try:
            if not hmac.compare_digest(str(username or "").strip().encode("utf-8"),
                                       str(env["username"]).encode("utf-8")):
                return False
        except Exception:
            return False
        if env.get("password_hash"):
            return verify_password(password or "", str(env["password_hash"]))
        try:
            return hmac.compare_digest((password or "").encode("utf-8"),
                                       str(env.get("password") or "").encode("utf-8"))
        except Exception:
            return False
    a = _load(path)
    if not a:
        return False
    try:
        if not hmac.compare_digest(str(username or "").strip().encode("utf-8"),
                                   a["username"].encode("utf-8")):
            return False
    except Exception:
        return False
    return verify_password(password or "", a["password_hash"])
