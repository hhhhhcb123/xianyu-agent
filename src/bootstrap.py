# -*- coding: utf-8 -*-
"""首次运行初始化：建表；数据库为空时自动写入演示种子数据。"""
from __future__ import annotations

from . import db
from .seed import seed


def ensure_database() -> bool:
    """确保表存在；如果没有任何商品数据，则写入演示数据。返回是否执行了 seed。"""
    db.init_db()
    con = db.connect()
    try:
        count = int(con.execute("SELECT COUNT(*) FROM products").fetchone()[0])
    finally:
        con.close()
    if count == 0:
        seed()
        return True
    return False
