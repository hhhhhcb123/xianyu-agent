# -*- coding: utf-8 -*-
"""M1 种子数据：5 个模拟商品 + FAQ + 3 段模拟会话（含连续消息样例）。

用法：python -m src.seed [--force]
"""
from __future__ import annotations

import json
import sys

from . import db
from .config import DB_PATH

PRODUCTS = [
    {
        "id": "P001",
        "title": "索尼 WH-1000XM4 头戴式降噪耳机",
        "price": 799,
        "floor_price": 720,
        "condition": "95新（2024 年购入，耳罩无磨损，功能正常）",
        "specs": "黑色；蓝牙 5.0；降噪开启续航约 30 小时；含原装收纳盒、充电线、说明书",
        "shipping": "西安发货；付款后 48 小时内发；中通包邮，可补差价发顺丰",
        "after_sale": "个人闲置，非质量问题不退不换；收到货 24 小时内发现功能问题可联系协商",
        "status": "on_sale",
    },
    {
        "id": "P002",
        "title": "任天堂 Switch OLED 白色 日版",
        "price": 1699,
        "floor_price": 1580,
        "condition": "99新（只玩过 2 次，箱说全）",
        "specs": "日版 OLED；白色主机；含原装底座、手柄、充电器；不含游戏卡带",
        "shipping": "成都发货；当天 22:00 前拍下当天发；顺丰包邮",
        "after_sale": "个人闲置，非质量问题不退不换；质量问题 7 天内联系",
        "status": "on_sale",
    },
    {
        "id": "P003",
        "title": "iPad Air 5 64G 银色 WiFi 版",
        "price": 2399,
        "floor_price": 2200,
        "condition": "9成新（边角轻微磕碰，屏幕无划痕，电池健康 92%）",
        "specs": "64G；WiFi 版；银色；配原装充电头 + 数据线",
        "shipping": "西安发货；24 小时内发；顺丰包邮",
        "after_sale": "非质量问题不退不换；质量问题 7 天内联系",
        "status": "on_sale",
    },
    {
        "id": "P004",
        "title": "罗技 G304 无线游戏鼠标（全新未拆封）",
        "price": 169,
        "floor_price": 150,
        "condition": "全新未拆封（黑色）",
        "specs": "黑色；全新未拆封；官方标配（鼠标 + 接收器 + 电池）",
        "shipping": "西安发货；24 小时内发；中通包邮",
        "after_sale": "全新未拆封，拆封后不退不换；质量问题走官方保修",
        "status": "on_sale",
    },
    {
        "id": "P005",
        "title": "考研英语一历年真题黄皮书全套",
        "price": 35,
        "floor_price": 20,
        "condition": "九成新（前 10 页有少量荧光笔笔记，其余干净）",
        "specs": "2010–2024 英语一；黄皮书全套 3 本",
        "shipping": "西安发货；48 小时内发；中通包邮",
        "after_sale": "二手书籍，不退不换",
        "status": "on_sale",
    },
]

# (product_id | None, question, answer, tags)
FAQS = [
    ("P001", "包邮吗？", "包邮（中通快递），可以补差价发顺丰。", "shipping"),
    ("P001", "能便宜一点吗？", "标价 799 元，可以小刀到 720 元；低于 720 元不卖。（议价需卖家确认）", "bargain"),
    ("P001", "什么时候发货？", "西安发货，付款后 48 小时内发出。", "shipping"),
    ("P001", "有发票吗？", "个人闲置，不开发票。", "invoice"),
    ("P001", "有降噪吗", "支持主动降噪。", "specs"),
    ("P001", "续航多久", "降噪开启约 30 小时续航。", "specs"),
    ("P001", "配件齐吗", "含原装收纳盒、充电线、说明书。", "specs"),
    ("P002", "是日版吗", "是日版 OLED。", "specs"),
    ("P002", "带游戏吗", "不含游戏卡带。", "specs"),
    ("P002", "什么时候发货", "成都发货；当天 22:00 前拍下当天发，顺丰包邮。", "shipping"),
    ("P002", "箱说全吗", "箱说全，只玩过 2 次。", "condition"),
    ("P003", "电池健康多少", "电池健康 92%。", "condition"),
    ("P003", "有磕碰吗", "边角有轻微磕碰，屏幕无划痕。", "condition"),
    ("P003", "是什么版本", "64G 银色 WiFi 版。", "specs"),
    ("P003", "带充电器吗", "配原装充电头 + 数据线。", "specs"),
    ("P004", "是全新的吗", "全新未拆封，黑色。", "condition"),
    ("P004", "拆封能退吗", "拆封后不退不换；质量问题走官方保修。", "after_sale"),
    ("P005", "有笔记吗", "前 10 页有少量荧光笔笔记，其余干净。", "condition"),
    ("P005", "是哪几年的", "2010–2024 年英语一真题。", "specs"),
    ("P005", "是全套吗", "黄皮书全套 3 本。", "specs"),
    (None, "支持退货吗", "个人闲置商品非质量问题不退不换；具体以商品说明为准。", "after_sale"),
    (None, "支持验货宝吗", "暂不支持验货宝。", "shipping"),
]

# 模拟会话（含连续消息样例 "在吗 / 这个还在吗 / 多少钱"）
CONVERSATIONS = [
    {
        "id": "c-001", "buyer_id": "b-xiaoming", "buyer_name": "小明", "product_id": "P001",
        "messages": [
            ("buyer", "在吗", None),
            ("buyer", "这个耳机还在吗", None),
            ("seller", "在的，95 新索尼 WH-1000XM4，有什么想了解的？", None),
            ("buyer", "多少钱", None),
        ],
    },
    {
        "id": "c-002", "buyer_id": "b-azhe", "buyer_name": "阿哲", "product_id": "P002",
        "messages": [
            ("buyer", "switch 是日版吗", None),
            ("buyer", "带游戏吗", None),
        ],
    },
    {
        "id": "c-003", "buyer_id": "b-linfeng", "buyer_name": "林峰", "product_id": "P003",
        "messages": [
            ("buyer", "电池健康多少", None),
            ("buyer", "有磕碰吗", None),
        ],
    },
]

ORDERS = [
    {"order_no": "XY20261228001", "product_id": "P001", "buyer_id": "b-xiaoming",
     "status": "待发货", "tracking_no": None},
]


def seed(force: bool = False) -> None:
    db.init_db()
    con = db.connect()
    n = con.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if n and not force:
        con.close()
        print("already seeded")
        return
    if force:
        for t in db.ALL_TABLES:
            con.execute(f"DELETE FROM {t}")
    for p in PRODUCTS:
        con.execute(
            """INSERT INTO products (id, title, price, floor_price, condition, specs,
                                    shipping, after_sale, status, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,datetime('now','localtime'))""",
            (p["id"], p["title"], p["price"], p["floor_price"], p["condition"], p["specs"],
             p["shipping"], p["after_sale"], p["status"]),
        )
    for pid, q, a, tags in FAQS:
        con.execute("INSERT INTO faqs (product_id, question, answer, tags) VALUES (?,?,?,?)",
                    (pid, q, a, tags))
    for o in ORDERS:
        con.execute(
            "INSERT INTO orders (order_no, product_id, buyer_id, status, tracking_no, created_at) "
            "VALUES (?,?,?,?,?,datetime('now','localtime'))",
            (o["order_no"], o["product_id"], o["buyer_id"], o["status"], o["tracking_no"]),
        )
    for cv in CONVERSATIONS:
        con.execute(
            "INSERT INTO conversations (id, buyer_id, buyer_name, product_id, status, created_at) "
            "VALUES (?,?,?,?, 'listening', datetime('now','localtime'))",
            (cv["id"], cv["buyer_id"], cv["buyer_name"], cv["product_id"]),
        )
        for role, content, images in cv["messages"]:
            con.execute(
                "INSERT INTO messages (conversation_id, role, content, images, created_at) "
                "VALUES (?,?,?,?,datetime('now','localtime'))",
                (cv["id"], role, content,
                 json.dumps(images, ensure_ascii=False) if images else None),
            )
        con.execute("UPDATE conversations SET last_message_at=datetime('now','localtime') WHERE id=?",
                    (cv["id"],))
    con.commit()
    con.close()
    print(f"seeded: {len(PRODUCTS)} products, {len(FAQS)} faqs, "
          f"{len(CONVERSATIONS)} conversations, {len(ORDERS)} order")
    print("db:", DB_PATH)


if __name__ == "__main__":
    seed(force="--force" in sys.argv)
