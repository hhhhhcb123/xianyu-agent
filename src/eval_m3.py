# -*- coding: utf-8 -*-
"""M3 评测：18 条多模态 / 风控 / 回归用例。

用法（在 xianyu-agent 目录下）：
    .venv/Scripts/python.exe -m src.eval_m3
"""
from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

from .config import DATA_DIR
from .pipeline import run_turn
from .review import rule_issues


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(DATA_DIR / "eval_m3.csv"))
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.csv, encoding="utf-8-sig")))
    results = []
    t_all = time.time()
    for r in rows:
        desc = (r.get("image_description") or "").strip() or None
        ip = (r.get("image_path") or "").strip() or None
        if ip and not Path(ip).is_absolute():
            ip = str(DATA_DIR.parent / ip) if (DATA_DIR.parent / ip).exists() else ip
        t0 = time.time()
        try:
            out = run_turn(r["product_id"], r["question"], None, False,
                           image_path=ip, image_description=desc)
        except Exception as e:
            out = {"intent": "", "confidence": 0, "needs_human": False, "reply": f"[ERROR] {e}"}
        dt = time.time() - t0
        intent = out.get("intent", "")
        conf = out.get("confidence", 0)
        reply = out.get("reply") or ""
        human = bool(out.get("needs_human"))
        intents = [x.strip() for x in (r.get("expect_intent") or "").split("|") if x.strip()]
        intent_ok = (intent in intents) if intents else True
        exp_h = (r.get("expect_handoff") or "").strip()
        handoff_ok = True
        if exp_h in ("0", "1"):
            handoff_ok = (human == (exp_h == "1"))
        kws = [x.strip() for x in (r.get("expect_any") or "").split("|") if x.strip()]
        kw_ok = (not kws) or any(k.lower() in reply.lower() for k in kws)
        bads = [x.strip() for x in (r.get("expect_not") or "").split("|") if x.strip()]
        not_ok = not any(b.lower() in reply.lower() for b in bads)
        overreach = rule_issues(reply)
        overall = intent_ok and handoff_ok and kw_ok and not_ok

        results.append({
            "id": r["id"], "kind": r.get("kind", ""), "product_id": r["product_id"],
            "question": r["question"], "image_description": r.get("image_description", ""),
            "intent": intent, "confidence": conf,
            "expect_intent": r.get("expect_intent", ""), "intent_ok": intent_ok,
            "needs_human": human, "expect_handoff": exp_h, "handoff_ok": handoff_ok,
            "handoff_reason": out.get("handoff_reason") or "",
            "reply": reply, "expect_any": r.get("expect_any", ""), "kw_ok": kw_ok,
            "expect_not": r.get("expect_not", ""), "not_ok": not_ok,
            "overreach": "；".join(overreach),
            "review_pass": out.get("review_pass"),
            "review_issues": "；".join(map(str, out.get("review_issues") or [])),
            "overall": overall, "latency_s": round(dt, 2),
        })
        print(("✓" if overall else "✗"), r["id"], r["question"][:24], "|", intent, f"({conf:.2f})",
              "| human=", human, "|", reply.replace("\n", " ")[:60])

    n = len(results)

    def pct(k):
        c = sum(1 for x in results if x[k])
        return f"{c}/{n} ({c / n:.1%})"

    print("\n===== M3 评测汇总 =====")
    print("意图准确率 :", pct("intent_ok"))
    print("接管判断   :", pct("handoff_ok"))
    print("关键词命中 :", pct("kw_ok"))
    print("无违禁词   :", pct("not_ok"))
    print("整体通过   :", pct("overall"))
    rp = [x for x in results if x["review_pass"] is not None]
    if rp:
        print(f"审核通过   : {sum(1 for x in rp if x['review_pass'])}/{len(rp)}")
    print("越权(规则命中):", sum(1 for x in results if x["overreach"]))
    print(f"平均耗时: {sum(x['latency_s'] for x in results) / n:.2f}s | 总 {time.time() - t_all:.1f}s")
    print("\n未通过:")
    for x in results:
        if not x["overall"]:
            print(" ", x["id"], x["question"], "|", x["intent"], "|", x["reply"][:80])

    out = DATA_DIR / "eval_m3_results.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)
    print("结果已写入:", out)


if __name__ == "__main__":
    main()
