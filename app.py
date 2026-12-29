# -*- coding: utf-8 -*-
"""闲鱼个人卖家智能客服 · M4 工作台 + 数据看板（Streamlit）

运行：
    python -m streamlit run app.py
"""
from __future__ import annotations

import json
import os
import time

import pandas as pd
import streamlit as st

# Streamlit Community Cloud 的 Secrets 一般通过 st.secrets 读取；
# 在导入 src.config 之前写入环境变量，让本地 .env 与云端 Secrets 使用同一套配置读取逻辑。
try:
    _secrets = st.secrets
except Exception:
    _secrets = None
if _secrets is not None:
    for _key in (
        "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL",
        "VISION_API_KEY", "VISION_BASE_URL", "VISION_MODEL",
        "APP_USERNAME", "APP_PASSWORD", "APP_PASSWORD_HASH", "APP_REGISTER_CODE",
    ):
        try:
            if _key not in os.environ and _key in _secrets:
                os.environ[_key] = str(_secrets[_key])
        except Exception:
            pass

from src import auth, db, followup, metrics, web_state
from src.bootstrap import ensure_database
from src.seed import seed as reset_seed
from src.service import handle_buyer_message

st.set_page_config(page_title="闲鱼客服工作台 · Agent", page_icon="🐟", layout="wide")
try:
    ensure_database()
except Exception as _exc:
    st.error(f"数据库初始化失败：{_exc}")
    st.stop()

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


def _login_gate() -> None:
    """未登录时显示登录/注册页；登录或注册成功返回，否则停止执行脚本。"""
    if st.session_state.get("auth_user"):
        return

    st.markdown('<div class="wb-title">🐟 闲鱼客服工作台</div>', unsafe_allow_html=True)
    st.markdown('<div class="wb-sub">请先登录</div>', unsafe_allow_html=True)

    if not auth.is_configured():
        st.info("还没有账号：请到「注册新账号」创建第一个账号。密码只保存哈希值，不保存明文。")
    else:
        st.caption("请输入账号和密码；没有账号可以到「注册新账号」注册。")

    tab_login, tab_register = st.tabs(["登录", "注册新账号"])

    with tab_login:
        with st.form("auth_login_form"):
            u = st.text_input("用户名", key="login_user", max_chars=32)
            p = st.text_input("密码", type="password", key="login_pass")
            submitted = st.form_submit_button("登录", type="primary")
        if submitted:
            now = time.time()
            locked_until = float(st.session_state.get("auth_locked_until") or 0)
            if now < locked_until:
                st.error(f"尝试次数过多，请 {int(locked_until - now) + 1} 秒后再试。")
            elif auth.verify(u, p):
                st.session_state["auth_user"] = u.strip()
                st.session_state["auth_failures"] = 0
                st.session_state.pop("auth_locked_until", None)
                st.rerun()
            else:
                fails = int(st.session_state.get("auth_failures") or 0) + 1
                st.session_state["auth_failures"] = fails
                if fails >= 5:
                    st.session_state["auth_locked_until"] = now + 30
                    st.session_state["auth_failures"] = 0
                    st.error("连续输错 5 次，已锁定 30 秒。")
                else:
                    st.error("用户名或密码错误。")

    with tab_register:
        st.caption("注册后自动登录；密码至少 8 位。所有账号拥有同样的使用权限。")
        need_code = auth.registration_code_required()
        with st.form("auth_register_form"):
            ru = st.text_input("用户名", key="reg_user", max_chars=32,
                               placeholder="例如 zhangsan")
            rp1 = st.text_input("密码（至少 8 位）", type="password", key="reg_pw1")
            rp2 = st.text_input("确认密码", type="password", key="reg_pw2")
            rc = st.text_input("邀请码", key="reg_code", max_chars=64) if need_code else ""
            rsubmitted = st.form_submit_button("注册并登录", type="primary")
        if rsubmitted:
            ok, msg = auth.register(ru, rp1, rp2, invite_code=(rc if need_code else None))
            if ok:
                st.session_state["auth_user"] = ru.strip()
                st.session_state["auth_failures"] = 0
                st.rerun()
            else:
                st.error(msg)
    st.stop()


_login_gate()

st.markdown('<div class="wb-title">🐟 闲鱼客服工作台</div>', unsafe_allow_html=True)
st.markdown('<div class="wb-sub">意图 / 上下文 / 图片理解 / 审核 / 人工接管 / 网页监听 / 看板</div>',
            unsafe_allow_html=True)

page = st.sidebar.radio("页面", ["工作台", "网页监听", "数据看板"], key="page")

if st.sidebar.button("♻️ 重置演示数据"):
    reset_seed(force=True)
    st.session_state["results"] = {}
    st.rerun()

st.sidebar.markdown("---")
st.sidebar.caption(f"👤 已登录：{st.session_state.get('auth_user') or ''}")
if st.sidebar.button("🚪 退出登录"):
    st.session_state.pop("auth_user", None)
    st.session_state.pop("auth_failures", None)
    st.session_state.pop("auth_locked_until", None)
    st.session_state["results"] = {}
    st.rerun()


def _latest_result_from_db(conv_id: str):
    """网页监听会话的 AI 结果存在数据库里（suggestions + events），读最近一次。"""
    sugs = db.list_suggestions(conv_id, limit=1)
    if not sugs:
        return None
    sg = sugs[0]
    payload = {}
    evs = db.list_events("turn", conv_id)
    if evs:
        try:
            payload = json.loads(evs[-1].get("payload") or "{}")
        except Exception:
            payload = {}
    return {
        "intent": sg.get("intent") or "other",
        "confidence": float(sg.get("confidence") or 0),
        "reply": sg.get("reply") or "",
        "context": sg.get("evidence") or "",
        "review_pass": payload.get("review_pass"),
        "needs_human": bool(payload.get("needs_human", sg.get("status") == "needs_human")),
        "handoff_reason": payload.get("handoff_reason") or "",
    }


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
        if not res and conv_id.startswith("web-"):
            res = _latest_result_from_db(conv_id)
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

            if conv_id.startswith("web-"):
                st.caption("⚠️ 这是网页监听会话：AI 只给建议；这里的按钮只写本地记录，不会在闲鱼发送。请在闲鱼网页端手动回复。")
                if st.button("转人工", key="to_human", use_container_width=True):
                    db.set_conversation_status(conv_id, "human")
                    st.session_state["results"].pop(conv_id, None)
                    st.rerun()
            else:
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


def web_watch_page() -> None:
    st.markdown("### 🌐 网页监听（Edge）")
    st.caption("自动轮询 Edge 闲鱼页侧栏里的多个会话：联系人 / 商品 / 对方消息 → AI 建议。"
               "默认只出建议；开启自动发送后，只对 AI 判定可自动回复的消息在闲鱼网页端点发送。")

    _settings = web_state.load_settings()
    _auto_on = st.toggle(
        "🔐 自动发送 AI 建议回复（需人工接管 / 图片 / 未映射商品 不发送）",
        value=bool(_settings.get("auto_send")), key="web_auto_send_toggle")
    if bool(_auto_on) != bool(_settings.get("auto_send")):
        _settings["auto_send"] = bool(_auto_on)
        web_state.save_settings(_settings)
    st.caption("自动发送会真实在闲鱼网页端点「发送」：发送前会核对当前聊天联系人、要求输入框为空；"
               "失败不会自动重试，避免重复发。轮询时页面会自动切换会话，请尽量不要同时在 Edge 里手动聊天。")

    # 商品映射放在 fragment 外面：多会话轮询时「当前联系人」每 2 秒换一次，
    # 若跟随联系人自动刷新，用户根本来不及选商品。这里改成固定选择「会话 → 商品」。
    _mapping = web_state.load_mapping()
    _scan0 = web_state.load_scan()
    _state0 = web_state.load_state()
    _contacts: list[str] = []
    for _c in ([_state0.get("contact")] + list(_scan0.get("names") or [])
               + list((_mapping.get("by_contact") or {}).keys())):
        _c = str(_c or "").strip()
        if _c and _c not in _contacts and _c != "通知消息":
            _contacts.append(_c)
    if _contacts:
        with st.expander("🗂️ 商品映射（选择会话 → 对应知识库商品；首次使用先在这里设置）", expanded=True):
            _cur_contact = str(_state0.get("contact") or "")
            _idx = _contacts.index(_cur_contact) if _cur_contact in _contacts else 0
            _map_contact = st.selectbox("会话（联系人）", _contacts, index=_idx,
                                        key="map_contact_sel")
            _map_products = db.list_products()
            _map_opts = [""] + [pp["id"] for pp in _map_products]
            _map_cur = (_mapping.get("by_contact") or {}).get(_map_contact) or ""
            if _map_cur not in _map_opts:
                _map_cur = ""
            _map_sel = st.selectbox(
                f"「{_map_contact}」对应的知识库商品",
                _map_opts, index=_map_opts.index(_map_cur),
                format_func=lambda v: ("未映射（不调用 AI）" if not v
                                       else f"{v} · {(db.get_product(v) or {}).get('title', '')}"),
                key=f"map_product_sel_{_map_contact}",
            )
            if st.button("保存映射", key=f"map_save_{_map_contact}"):
                _mapping.setdefault("by_contact", {})
                if _map_sel:
                    _mapping["by_contact"][_map_contact] = _map_sel
                else:
                    _mapping["by_contact"].pop(_map_contact, None)
                web_state.save_mapping(_mapping)
                st.success("已保存：下一轮监听会按新映射处理。")

    @st.fragment(run_every="3s")
    def _live() -> None:
        state = web_state.load_state()
        if not state:
            st.info("还没有监听数据。请双击项目里的 `tools\\start_web_watch.cmd` 启动监听"
                    "（保持 Edge 打开闲鱼聊天页）。")
            return

        heartbeat = state.get("heartbeat") or 0
        age = max(0.0, time.time() - float(heartbeat)) if heartbeat else 9999.0
        alive = age < 30
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("监听状态", "🟢 运行中" if alive else "⚪ 未运行")
        c2.metric("当前联系人", state.get("contact") or "—")
        c3.metric("待处理消息", str(len(state.get("pending_texts") or [])))
        mapped = state.get("product_id") or ""
        c4.metric("对应商品", mapped if mapped else "未映射")
        if mapped:
            pprod = db.get_product(mapped) or {}
            if pprod:
                c4.caption(f"{pprod.get('title', '')} · ¥{pprod.get('price', 0):g}")

        win_title = (state.get("window") or {}).get("title", "")[:70]
        st.caption(f"心跳：{state.get('updated_at') or '—'}（{int(age)} 秒前） · 窗口：{win_title}")
        if not alive:
            st.warning("监听心跳超过 30 秒没更新：监听进程可能已停止。可重新双击 tools\\start_web_watch.cmd。")

        scan = web_state.load_scan()
        if scan:
            st.caption(f"🔄 多会话轮询：第 {scan.get('index', 0)} / {scan.get('total', 0)} 个"
                       f" · 第 {scan.get('cycle', 0)} 轮 · {scan.get('updated_at', '')}")
            scan_names = scan.get("names") or []
            if scan_names:
                st.caption("本轮：" + " · ".join(str(x) for x in scan_names[:12]))
        st.caption("自动发送：" + ("🟢 已开启" if (web_state.load_settings() or {}).get("auto_send")
                                 else "⚪ 关闭（只出建议）"))

        action = state.get("action") or ""
        action_text = state.get("action_text") or ""
        if not state.get("ok"):
            st.error(state.get("error") or "监听出错")
        elif action == "unmapped":
            st.warning(action_text)
        elif action == "processed":
            st.success(action_text)
        elif action in ("waiting", "processed_before", "skipped_notice"):
            st.info(action_text)
        else:
            st.warning(action_text)

        if state.get("pending_send"):
            st.info("✉️ 正在自动发送给 "
                    + str((state.get("pending_send") or {}).get("contact") or "") + " …")

        last_send = state.get("last_send") or {}
        if last_send:
            if last_send.get("ok"):
                st.success(f"📨 已自动发送给 {last_send.get('contact', '')} · {last_send.get('at', '')}")
            else:
                st.error(f"自动发送失败（{last_send.get('contact', '')}）：{last_send.get('error', '')}")

        item = state.get("item") or {}
        if item.get("id"):
            st.caption(f"页面商品：item_id = {item.get('id')} · {item.get('price_text', '')}")

        contact = state.get("contact") or ""

        msgs = state.get("messages") or []
        with st.container(border=True):
            st.markdown("**读取到的消息**（🧑 对方 / 🐟 我方 / 灰色是系统提示）")
            shown = 0
            for m in msgs[-10:]:
                txt = (m.get("text") or "").strip()
                if not txt:
                    continue
                shown += 1
                sp = m.get("speaker")
                if sp == "other":
                    with st.chat_message("user", avatar="🧑"):
                        st.markdown(txt)
                elif sp == "self":
                    with st.chat_message("assistant", avatar="🐟"):
                        st.markdown(txt)
                else:
                    st.caption("系统：" + txt[:160])
            if not shown:
                st.caption("（当前会话没有读到文字消息）")

        if state.get("pending_texts"):
            st.markdown("**待回复（对方最新、我方尚未回复）**")
            st.code("\n".join(state["pending_texts"]), language=None)

        results = state.get("results") or {}
        h = results.get(contact) or {}
        if not h and (state.get("handled") or {}).get("contact") == contact:
            h = state.get("handled") or {}
        if h:
            st.markdown("#### 🧠 AI 处理结果（本会话）")
            st.caption(f"{h.get('contact', '')} · {h.get('at', '')} · 会话 {h.get('conversation_id', '')}")
            if h.get("needs_human"):
                st.warning("🙋 需人工接管 · " + str(h.get("handoff_reason") or ""))
            elif h.get("sent"):
                st.success("✅ 可自动回复 · 📨 已自动发送")
            else:
                st.success("✅ 可自动回复")
            st.caption(f"意图 {h.get('intent')} · 置信度 {float(h.get('confidence') or 0):.2f}"
                       f" · 审核 {'通过' if h.get('review_pass') else '未通过/未审核'}"
                       f" · {h.get('latency_s', '—')}s")
            st.code(h.get("reply") or "", language=None)
            if h.get("sent"):
                st.caption("已通过自动发送发到闲鱼网页端。")
            else:
                st.caption("这是 AI 建议：可在闲鱼网页端手动回复（或开启上方自动发送）。")

        sends = state.get("sends") or []
        if sends:
            with st.expander(f"📨 自动发送记录（最近 {min(len(sends), 10)} 条）"):
                for s in sends[-10:][::-1]:
                    flag = "✅" if s.get("ok") else "❌"
                    st.caption(f"{flag} {s.get('at', '')} · {s.get('contact', '')} · {s.get('error', '') or 'OK'}")
                    if s.get("reply"):
                        st.code(s.get("reply") or "", language=None)

    _live()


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
elif page == "网页监听":
    web_watch_page()
else:
    dashboard()
