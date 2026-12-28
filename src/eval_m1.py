# -*- coding: utf-8 -*-
"""M1 评测：30 条问题 → 看回答是否命中关键词、是否编造。

用法（在 xianyu-agent 目录下）：
    .venv/Scripts/python.exe -m src.eval_m1
"""
from __future__ import annotations

import argparse
import csv
import time

from .config import DATA_DIR
from .qa import answer


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(DATA_DIR / "eval_m1.csv"))
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.csv, encoding="utf-8-sig")))
    results = []
    t_all = time.time()
    for r in rows:
        t0 = time.time()
        try:
            res = answer(r["product_id"], r["question"])
            ans = res["answer"]
            hits = res.get("faq_hits") or []
            top = hits[0]["question"] if hits else ""
        except Exception as e:  # 记录错误，不中断整批评测
            ans, hits, top = f"[ERROR] {e}", [], ""
        kws = [x.strip() for x in (r.get("expect_any") or "").split("|") if x.strip()]
        bads = [x.strip() for x in (r.get("expect_not") or "").split("|") if x.strip()]
        kw_ok = (not kws) or any(k.lower() in ans.lower() for k in kws)
        not_ok = not any(b.lower() in ans.lower() for b in bads)
        ok = kw_ok and not_ok
        results.append({
            "id": r["id"], "product_id": r["product_id"], "question": r["question"],
            "answer": ans, "expect_any": r.get("expect_any", ""), "expect_not": r.get("expect_not", ""),
            "kw_ok": kw_ok, "not_ok": not_ok, "passed": ok,
            "top_faq": top, "note": r.get("note", ""),
        })
        print(("✓" if ok else "✗"), r["id"], r["question"], "→", ans.replace("\n", " ")[:70])

    n = len(results)
    passed = sum(1 for x in results if x["passed"])
    print("\n===== M1 评测汇总 =====")
    print(f"整体通过: {passed}/{n} ({passed / n:.1%})")
    print(f"关键词命中: {sum(1 for x in results if x['kw_ok'])}/{n}")
    print(f"无编造: {sum(1 for x in results if x['not_ok'])}/{n}")
    print(f"总耗时: {time.time() - t_all:.1f}s")

    out = DATA_DIR / "eval_m1_results.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)
    print("结果已写入:", out)


if __name__ == "__main__":
    main()
