# -*- coding: utf-8 -*-
"""多账号登录：本地文件保存 PBKDF2-SHA256 哈希，不保存明文。

- 支持登录 + 注册新账号（多个账号保存在 data/auth.json）
- 仍兼容旧的单账号 auth.json 格式（{"username": ..., "password_hash": ...}）
- 如果设置了 APP_USERNAME + APP_PASSWORD（或 APP_PASSWORD_HASH），该环境变量账号
  可与 data/auth.json 中注册的账号同时使用
- 如果设置了 APP_REGISTER_CODE，注册时必须填写相同的邀请码；未设置则开放注册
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


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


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


def _load_users(path: str | Path | None = None) -> dict:
    """读取 data/auth.json 中的用户表，兼容旧的单账号格式。"""
    p = _path(path)
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        if isinstance(raw.get("users"), dict):
            out: dict = {}
            for name, rec in raw["users"].items():
                if isinstance(rec, dict) and rec.get("password_hash"):
                    out[str(name)] = {
                        "password_hash": str(rec["password_hash"]),
                        "created_at": str(rec.get("created_at") or ""),
                    }
            return out
        # 旧格式：{"username": ..., "password_hash": ..., "updated_at": ...}
        if raw.get("username") and raw.get("password_hash"):
            return {str(raw["username"]): {
                "password_hash": str(raw["password_hash"]),
                "created_at": str(raw.get("updated_at") or ""),
            }}
        return {}
    except Exception:
        return {}


def _save_users(users: dict, path: str | Path | None = None) -> None:
    p = _path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {"users": users, "updated_at": _now()}
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def _validate_new_credentials(username: str, password: str,
                              confirm: str | None) -> str:
    username = (username or "").strip()
    if len(username) < 2 or len(username) > 32:
        return "用户名长度需为 2~32 个字符。"
    if any(ch.isspace() for ch in username):
        return "用户名不能包含空格。"
    if len(password or "") < MIN_PASSWORD_LEN:
        return f"密码至少 {MIN_PASSWORD_LEN} 位。"
    if len(password or "") > MAX_PASSWORD_LEN:
        return f"密码不能超过 {MAX_PASSWORD_LEN} 位。"
    if confirm is not None and password != confirm:
        return "两次输入的密码不一致。"
    return ""


def is_configured(path: str | Path | None = None) -> bool:
    """是否至少有一个可用账号（环境变量账号或已注册账号）。"""
    return bool(_env_credentials()) or bool(_load_users(path))


def list_users(path: str | Path | None = None) -> list[str]:
    names = set(_load_users(path).keys())
    env = _env_credentials()
    if env:
        names.add(str(env.get("username") or ""))
    return sorted(n for n in names if n)


def get_username(path: str | Path | None = None) -> str:
    env = _env_credentials()
    if env:
        return str(env.get("username") or "")
    users = _load_users(path)
    return next(iter(users), "")


def registration_code_required() -> bool:
    return bool((os.getenv("APP_REGISTER_CODE") or "").strip())


def register(username: str, password: str, confirm: str | None = None,
             invite_code: str | None = None,
             path: str | Path | None = None) -> tuple[bool, str]:
    """注册新账号（写入 data/auth.json，密码哈希保存）。"""
    required_code = (os.getenv("APP_REGISTER_CODE") or "").strip()
    if required_code:
        try:
            ok_code = hmac.compare_digest(
                str(invite_code or "").strip().encode("utf-8"),
                required_code.encode("utf-8"))
        except Exception:
            ok_code = False
        if not ok_code:
            return False, "邀请码不正确。"
    username = (username or "").strip()
    err = _validate_new_credentials(username, password, confirm)
    if err:
        return False, err
    env = _env_credentials()
    users = _load_users(path)
    if username in users or (env and username == str(env.get("username") or "")):
        return False, "用户名已被占用。"
    users[username] = {
        "password_hash": _hash_password(password or ""),
        "created_at": _now(),
    }
    try:
        _save_users(users, path)
    except Exception as e:
        return False, f"保存账号失败：{e}"
    return True, "注册成功。"


def create_account(username: str, password: str, confirm: str | None = None,
                   path: str | Path | None = None) -> tuple[bool, str]:
    """兼容旧接口：在没有环境变量账号、也没有任何账号时创建第一个账号。"""
    if _env_credentials():
        return False, "当前账号由环境变量/平台 Secrets 管理（APP_USERNAME / APP_PASSWORD），无需在页面创建。"
    if _load_users(path):
        return False, "已存在账号。如需新增账号，请使用注册功能。"
    username = (username or "").strip()
    err = _validate_new_credentials(username, password, confirm)
    if err:
        return False, err
    users = {username: {"password_hash": _hash_password(password or ""),
                        "created_at": _now()}}
    try:
        _save_users(users, path)
    except Exception as e:
        return False, f"保存账号失败：{e}"
    return True, "管理员账号已创建。"


def verify(username: str, password: str, path: str | Path | None = None) -> bool:
    """校验登录：先看环境变量账号，再看 data/auth.json 中的注册账号。"""
    uname = str(username or "").strip()
    env = _env_credentials()
    if env:
        try:
            if hmac.compare_digest(uname.encode("utf-8"),
                                   str(env.get("username") or "").encode("utf-8")):
                if env.get("password_hash"):
                    return verify_password(password or "", str(env["password_hash"]))
                try:
                    return hmac.compare_digest((password or "").encode("utf-8"),
                                               str(env.get("password") or "").encode("utf-8"))
                except Exception:
                    return False
        except Exception:
            pass
    rec = _load_users(path).get(uname)
    if not rec:
        return False
    return verify_password(password or "", rec.get("password_hash", ""))
