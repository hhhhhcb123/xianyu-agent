# -*- coding: utf-8 -*-
"""闲鱼个人卖家智能客服 · M4 工作台 + 数据看板（Streamlit）

运行：
    python -m streamlit run app.py
"""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from src import db, followup, metrics
from src.seed import seed as reset_seed
from src.service import handle_buyer_message

st.set_page_config(page_title="闲鱼客服工作台 · Agent", page_icon="🐟", layout="wide")

st.markdown(
    """
<style>
/* ===== 闲鱼黄主题 ===== */
.stApp {
  background:
    radial-gradient(900px 500px at 8% -12%, rgba(255,214,0,.34), transparent 60%),
    radial-gradient(760px 460px at 100% 0%, rgba(255,235,150,.55), transparent 60%),
    #FFFBEE;
}
header[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 3.2rem; }
.wb-title { font-size: 28px; font-weight: 800; color: #1F2328; }
.wb-sub { color: #8A7A46; font-size: 13px; margin-bottom: 8px; }
.wb-chip { display:inline-block; padding:2px 10px; border-radius:999px;
           background:#FFDA44; color:#1F2937; font-weight:700; font-size:12px; }
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #FFFBEA 0%, #FFF3BF 100%);
  border-right: 1px solid rgba(230,180,0,.28);
}
.stButton > button, .stDownloadButton > button {
  border-radius: 10px;
  border: 1px solid rgba(230,180,0,.5);
}
[data-testid="stChatMessage"] {
  border-radius: 14px;
  background: #FFFDF2;
  border: 1px solid rgba(230,180,0,.20);
}
</style>
""",
    unsafe_allow_html=True,
)

st.markdown('<div class="wb-title">🐟 闲鱼客服工作台</div>', unsafe_allow_html=True)
st.markdown('<div class="wb-sub">M4 · 意图 / 上下文 / 图片理解 / 审核 / 人工接管 / 看板</div>',
            unsafe_allow_html=True)

page = st.sidebar.radio("页面", ["工作台", "数据看板"], key="page")

if st.sidebar.button("♻️ 重置演示数据"):
    reset_seed(force=True)
    st.session_state["results"] = {}
    st.rerun()


def workbench() -> None:
    if "results" not in st.session_state:
        st.session_state["results"] = {}

    convs = db.list_conversations()
    if not convs:
        st.error("没有会话数据：请先运行  python -m src.seed --force")
        return

    labels = {}
    for c in convs:
        p0 = db.get_product(c["product_id"]) or {}
        labels[c["id"]] = f"{c['buyer_name']} · {(p0.get('title') or '')[:18]}"

    conv_id = st.sidebar.radio("会话列表", list(labels), format_func=lambda k: labels[k],
                               key="conv_id")
    conv = db.get_conversation(conv_id)
    product = db.get_product(conv["product_id"]) or {}

    st.sidebar.markdown("---")
    st.sidebar.caption(f"会话状态：{conv.get('status') or 'listening'}")
    _mem = db.get_buyer_memory(conv.get("buyer_id") or "")
    if _mem:
        st.sidebar.caption(f"买家标签：{_mem.get('tags') or '[]'} ｜ 上次意图：{_mem.get('last_intent') or '—'}")
    else:
        st.sidebar.caption("买家标签：（新客，暂无记忆）")

    img_desc = st.sidebar.text_input("图片描述（可选，模拟 VLM 输出）", key="img_desc",
                                     placeholder="例：卖家发来的照片里屏幕有裂纹")
    st.sidebar.caption("填了它 → 这轮消息会带上『图片理解』")

    left, right = st.columns([2.2, 1])

    with left:
        st.markdown(f"### {conv['buyer_name']} · {product.get('title', '')}")
        st.caption(f"¥{product.get('price', 0):g} · {product.get('condition', '')}")
        if conv.get("status") == "human":
            st.warning("此会话已转人工（卖家本人处理中）")

        for m in db.get_messages(conv_id):
            role = "user" if m["role"] == "buyer" else "assistant"
            with st.chat_message(role, avatar="🧑" if role == "buyer" else "🐟"):
                st.markdown(m.get("content") or "")

    with right:
        st.markdown("### 🤖 AI 面板")
        res = st.session_state["results"].get(conv_id)
        if not res:
            st.info("在下方输入买家消息 → 这里会出现：意图 / 置信度 / 建议回复 / 依据 / 发送或转人工")
        else:
            st.markdown(f'<span class="wb-chip">{res.get("intent", "other")}</span>',
                        unsafe_allow_html=True)
            st.caption(f"置信度 {float(res.get('confidence') or 0):.2f}")
            if res.get("needs_human"):
                st.warning("🙋 需人工接管 · " + str(res.get("handoff_reason") or ""))
            else:
                st.success("✅ 可自动回复")
            st.markdown("**建议回复**")
            st.write(res.get("reply") or "")
            if res.get("review_pass") is not None:
                if res.get("review_pass"):
                    st.caption("审核：✅ 通过")
                else:
                    st.caption("审核：❌ 未通过 — " + str(res.get("review_issues"))[:200])
            with st.expander("依据 / 上下文"):
                st.text(res.get("context") or "")

            b1, b2 = st.columns(2)
            if b1.button("发送该回复", key="send_reply", use_container_width=True):
                db.add_message(conv_id, "seller", res.get("reply") or "")
                db.add_event(conv_id, "sent", json.dumps(
                    {"reply": (res.get("reply") or "")[:300]}, ensure_ascii=False))
                st.session_state["results"].pop(conv_id, None)
                st.rerun()
            if b2.button("转人工", key="to_human", use_container_width=True):
                db.set_conversation_status(conv_id, "human")
                st.session_state["results"].pop(conv_id, None)
                st.rerun()

    q = st.chat_input("模拟买家消息，例如：这个多少钱？")
    if q:
        with st.spinner("Agent 思考中…"):
            res = handle_buyer_message(conv_id, q,
                                       image_description=(img_desc.strip() or None))
        st.session_state["results"][conv_id] = res
        st.rerun()


def dashboard() -> None:
    st.markdown("### 📊 数据看板")
    d = metrics.collect()
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("对话轮次", d["total"])
    c2.metric("自动回复覆盖率", f"{d['auto_coverage']:.0%}")
    c3.metric("人工接管率", f"{d['takeover_rate']:.0%}")
    c4.metric("平均响应", f"{d['avg_latency']:.2f}s")
    c5.metric("P90 响应", f"{d['p90_latency']:.2f}s")

    if d["total"] == 0:
        st.info("还没有对话数据：去「工作台」发几条消息，或运行  python -m src.listener 的模拟 batch。")
    else:
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**意图分布**")
            df = pd.DataFrame(sorted(d["intent_counts"].items(), key=lambda x: -x[1]),
                              columns=["意图", "数量"]).set_index("意图")
            st.bar_chart(df)
        with col2:
            st.markdown("**人工接管原因**")
            if d["reason_counts"]:
                st.dataframe(pd.DataFrame(sorted(d["reason_counts"].items(), key=lambda x: -x[1]),
                                          columns=["原因", "次数"]), hide_index=True)
            else:
                st.caption("暂无接管")
            st.caption(f"审核未通过：{d['review_fail']} 次")

        with st.expander("最近 15 轮对话"):
            if d["recent"]:
                st.dataframe(pd.DataFrame([
                    {"时间": e.get("created_at"), "会话": e.get("conversation_id"),
                     "问题": e.get("question", "")[:30], "意图": e.get("intent"),
                     "置信度": e.get("confidence"), "人工": e.get("needs_human"),
                     "耗时s": e.get("latency_s")}
                    for e in reversed(d["recent"])
                ]), hide_index=True)

    st.markdown("### 🧪 离线评测")
    ev = metrics.eval_summary()
    cols = st.columns(3)
    if "m1" in ev:
        cols[0].metric("M1 知识问答", f"{ev['m1']['overall']:.0%}", f"{ev['m1']['total']} 条")
    if "m2" in ev:
        cols[1].metric("M2 意图准确率", f"{ev['m2']['intent_acc']:.0%}", f"{ev['m2']['total']} 条")
        st.caption("M2 整体通过 {:.0%} · 无效回复率 {:.1%} · 越权 {}".format(
            ev['m2']['overall'], ev['m2']['invalid_rate'], ev['m2']['overreach']))
    if "m3" in ev:
        cols[2].metric("M3 多模态/风控", f"{ev['m3']['overall']:.0%}", f"{ev['m3']['total']} 条")
        st.caption("M3 意图准确率 {:.0%} · 越权 {}".format(ev['m3']['intent_acc'], ev['m3']['overreach']))

    st.markdown("### 💤 沉默买家跟进（≥24h，仅一次）")
    cands = followup.candidates()
    if not cands:
        st.caption("暂无 ≥24h 没动静的高意向买家。")
    else:
        for c in cands[:10]:
            p = db.get_product(c.get("product_id") or "") or {}
            st.write(f"- **{c['buyer_name']}** · {p.get('title', '')} · 上次消息 {c.get('last_message_at')}")
            if st.button(f"生成跟进话术（{c['id']}）", key=f"fu-{c['id']}"):
                text = followup.build_followup(c)
                followup.mark_followup(c, text)
                st.success(text)
                st.rerun()


if page == "工作台":
    workbench()
else:
    dashboard()
