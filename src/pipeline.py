# -*- coding: utf-8 -*-
"""M3 · 对话核心：LangGraph 状态机

    vision → intent ──┬─(auto)──▶ context → generate → review → END
                      └─(handoff)▶ handoff → END

自动处理：price_ask / detail / shipping / order / chitchat / other
人工接管：bargain / after_sales / image / 低置信度 / 审核不通过 / 无依据
          + M3: 负面风险词 / 图片理解失败 / 图片显示问题
"""
from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import context, db, risk, vision
from . import intent as intent_mod
from . import reply as reply_mod
from . import review as review_mod

HANDOFF_INTENTS = {"bargain", "after_sales", "image"}
CONF_THRESHOLD = 0.6

HANDOFF_MESSAGES = {
    "bargain": "议价需要卖家本人确认，我先把你的消息转给卖家～",
    "after_sales": "售后问题需要卖家本人核实处理，已帮你转给卖家。",
    "image": "收到图片～这个需要卖家本人看一下，已转给卖家。",
    "low_confidence": "这个问题我不太确定，已转给卖家，请稍等。",
    "review_failed": "这个问题我需要和卖家确认一下，稍后回复你～",
    "no_basis": "这个问题资料里没写，已转给卖家确认后回复你。",
    "vision_unavailable": "收到图片，我这边没法确认图片内容，已转给卖家～",
    "image_issue": "从图片看商品可能有问题，已转给卖家本人确认～",
    "risk": "已收到，你的问题我转给卖家本人处理。",
}


class TurnState(TypedDict, total=False):
    conversation_id: str
    product_id: str
    question: str
    intent: str
    confidence: float
    order_no: str | None
    needs_human: bool
    handoff_reason: str
    context: str
    draft: str
    reply: str
    review_pass: bool | None
    review_issues: list[str]
    revised_used: bool
    image_path: str | None
    image_description: str | None
    image_analysis: dict | None


def _product_title(product_id: str) -> str:
    p = db.get_product(product_id) if product_id else None
    return p["title"] if p else ""


def _img_text(a: dict | None) -> str:
    if not a or not a.get("ok"):
        return ""
    bits = [str(a.get("caption") or "").strip()]
    if a.get("extracted_text"):
        bits.append(f"图片文字：{a['extracted_text']}")
    if a.get("issue") and str(a["issue"]) not in ("无", ""):
        bits.append(f"图片中看到的问题：{a['issue']}")
    return "【图片理解】" + "；".join(x for x in bits if x)


def vision_node(state: TurnState) -> dict:
    if state.get("image_description"):
        return {"image_analysis": {"ok": True, "caption": state["image_description"],
                                   "extracted_text": "", "issue": "", "confidence": 0.9,
                                   "provider": "manual"}}
    path = state.get("image_path")
    if path:
        return {"image_analysis": vision.analyze_image(path, state.get("question", ""))}
    return {}


def intent_node(state: TurnState) -> dict:
    q = state["question"]
    img = _img_text(state.get("image_analysis"))
    if img:
        q = q + "\n" + img
    conv_id = state.get("conversation_id")
    hist = context.history_text(conv_id, 4) if conv_id else ""
    res = intent_mod.classify(q, product_title=_product_title(state.get("product_id", "")), history=hist)
    return {"intent": res["intent"], "confidence": res["confidence"], "order_no": res.get("order_no")}


def _handoff_reason(state: TurnState) -> str | None:
    if state.get("intent") in HANDOFF_INTENTS:
        return state["intent"]
    if risk.risk_flags(state.get("question", "")):
        return "risk"
    if (state.get("confidence") or 0) < CONF_THRESHOLD:
        return "low_confidence"
    a = state.get("image_analysis")
    if a is not None:
        if not a.get("ok"):
            return "vision_unavailable"
        if a.get("issue") and str(a["issue"]) not in ("无", ""):
            return "image_issue"
    return None


def route_after_intent(state: TurnState) -> str:
    return "handoff" if _handoff_reason(state) else "auto"


def context_node(state: TurnState) -> dict:
    text, _hits = context.build_context(
        state.get("product_id", ""), state["question"], state.get("conversation_id")
    )
    img = _img_text(state.get("image_analysis"))
    if img:
        text = text + "\n\n" + img
    return {"context": text}


def generate_node(state: TurnState) -> dict:
    draft = reply_mod.generate_reply(state["intent"], state["question"], state["context"])
    return {"draft": draft, "reply": draft}


def review_node(state: TurnState) -> dict:
    r = review_mod.review_reply(state["question"], state["context"], state["draft"])
    if r["pass"]:
        out = {"reply": r["final_reply"], "review_pass": True, "review_issues": r["issues"],
               "revised_used": r.get("revised_used", False)}
        # 知识库没依据（模型按规则说「资料里没写」）→ 也转人工
        if "资料里没写" in (r["final_reply"] or "") or "没提到" in (r["final_reply"] or ""):
            out["needs_human"] = True
            out["handoff_reason"] = "no_basis"
        return out
    issues_text = "；".join(str(x) for x in r["issues"])
    final = r["final_reply"]
    reason = "review_failed"
    # 审核判定「常识推断 / 无依据」时，审核给的修正版也可能还是在推断 → 统一保守回复
    if any(k in issues_text for k in ("推断", "常识", "无依据", "没有依据", "资料外")):
        final = HANDOFF_MESSAGES["no_basis"]
        reason = "no_basis"
    return {"reply": final, "review_pass": False, "review_issues": r["issues"],
            "revised_used": r.get("revised_used", False), "needs_human": True,
            "handoff_reason": reason}


def handoff_node(state: TurnState) -> dict:
    reason = state.get("handoff_reason") or _handoff_reason(state) or "low_confidence"
    return {"needs_human": True, "handoff_reason": reason,
            "reply": HANDOFF_MESSAGES.get(reason, HANDOFF_MESSAGES["low_confidence"]),
            "review_pass": None}


def build_graph():
    g = StateGraph(TurnState)
    g.add_node("vision", vision_node)
    g.add_node("intent", intent_node)
    g.add_node("context", context_node)
    g.add_node("generate", generate_node)
    g.add_node("review", review_node)
    g.add_node("handoff", handoff_node)

    g.add_edge(START, "vision")
    g.add_edge("vision", "intent")
    g.add_conditional_edges("intent", route_after_intent,
                            {"auto": "context", "handoff": "handoff"})
    g.add_edge("context", "generate")
    g.add_edge("generate", "review")
    g.add_edge("review", END)
    g.add_edge("handoff", END)
    return g.compile()


_GRAPH = None


def get_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    return _GRAPH


def run_turn(product_id: str, question: str, conversation_id: str | None = None,
             update_memory: bool = False, image_path: str | None = None,
             image_description: str | None = None) -> dict:
    """跑一轮对话（M3）。返回最终 state 字典。"""
    init: TurnState = {
        "product_id": product_id,
        "question": question,
        "needs_human": False,
        "review_pass": None,
        "review_issues": [],
    }
    if conversation_id:
        init["conversation_id"] = conversation_id
    if image_path:
        init["image_path"] = image_path
    if image_description:
        init["image_description"] = image_description
    out = get_graph().invoke(init)

    if update_memory and conversation_id:
        conv = db.get_conversation(conversation_id)
        if conv and conv.get("buyer_id"):
            context.update_memory(conv["buyer_id"], product_id or conv.get("product_id") or "",
                                  out.get("intent", "other"))
    return out
