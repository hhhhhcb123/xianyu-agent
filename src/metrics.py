# -*- coding: utf-8 -*-
"""M4 · 指标看板的数据计算（来自 events 表的 turn 事件 + 评测结果 CSV）。"""
from __future__ import annotations

import csv
import json
import statistics
from collections import Counter

from . import db
from .config import DATA_DIR


def _turn_events():
    out = []
    for r in db.list_events(type_="turn"):
        try:
            d = json.loads(r["payload"])
        except Exception:
            continue
        d["created_at"] = r["created_at"]
        d["conversation_id"] = r["conversation_id"]
        out.append(d)
    return out


def collect() -> dict:
    evs = _turn_events()
    n = len(evs)
    human = sum(1 for e in evs if e.get("needs_human"))
    auto = n - human
    lat = [float(e.get("latency_s") or 0) for e in evs]
    out = {
        "total": n,
        "auto": auto,
        "human": human,
        "auto_coverage": (auto / n) if n else 0.0,
        "takeover_rate": (human / n) if n else 0.0,
        "avg_latency": (sum(lat) / n) if n else 0.0,
        "p50_latency": statistics.median(lat) if lat else 0.0,
        "p90_latency": (sorted(lat)[max(0, int(0.9 * len(lat)) - 1)] if lat else 0.0),
        "intent_counts": dict(Counter(e.get("intent") or "other" for e in evs)),
        "reason_counts": dict(Counter(e.get("handoff_reason") for e in evs if e.get("handoff_reason"))),
        "review_fail": sum(1 for e in evs if e.get("review_pass") is False),
        "recent": evs[-15:],
    }
    return out


def eval_summary() -> dict:
    out = {}
    for name in ("m1", "m2", "m3"):
        path = DATA_DIR / f"eval_{name}_results.csv"
        if not path.exists():
            continue
        rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
        n = len(rows)
        if not n:
            continue
        if name == "m1":
            out[name] = {"total": n, "overall": sum(1 for r in rows if r.get("passed") == "True") / n}
            continue
        int_ok = sum(1 for r in rows if r.get("intent_ok") == "True")
        kw_ok = sum(1 for r in rows if r.get("kw_ok") == "True")
        out[name] = {
            "total": n,
            "intent_acc": int_ok / n,
            "invalid_rate": 1 - kw_ok / n,
            "overall": sum(1 for r in rows if r.get("overall") == "True") / n,
            "overreach": sum(1 for r in rows if (r.get("overreach") or "").strip()),
        }
    return out
