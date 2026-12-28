# 闲鱼个人卖家智能客服 Agent · M1–M4 验收报告（M5 交付）

日期：2026-12-28

---

## 1. 总览

| 里程碑 | 状态 | 关键结果 |
|---|---|---|
| M1 知识底座 | ✅ | 5 商品 / 22 FAQ / 3 会话 / 1 订单；知识问答 30/30 |
| M2 对话核心 | ✅ | 50 条：意图 100% · 接管判断 100% · 越权 0 |
| M3 多模态 + 接管 | ✅ | 18 条：18/18 · 越权 0 · 工作台 UI |
| M4 自动化 & 看板 | ✅ | 模拟监听批次 3 轮；看板指标：覆盖率 67% / 接管率 33% / 平均 2.79s |
| M5 评测 & 交付 | ✅ | 本文档 + README |

---

## 2. 功能对照 PRD

| PRD 功能 | 落地 |
|---|---|
| FR-01 连续输入聚合 | `src/aggregate.py`（2.5s 窗口，同一会话买家连续消息合并）|
| FR-02 意图识别 | `src/intent.py`：9 类 + confidence + order_no |
| FR-03 上下文与记忆 | `src/context.py`：商品卡 / FAQ / 订单 / 买家记忆 / 最近对话；`update_memory` 更新 tags |
| FR-04 知识库 | `src/knowledge.py`：商品卡 + FAQ bigram 检索（M1）|
| FR-05 多模态 | `src/vision.py`：OpenAI 兼容 VLM 接口 + pipeline 注入「图片理解」；无 key → 转人工 |
| FR-06 回复生成 + 审核 | `src/reply.py`（按意图路由 prompt）+ `src/review.py`（规则 + DeepSeek 二审）|
| FR-07 人工接管 | `src/pipeline.py`：bargain/after_sales/image/低置信度/review_failed/no_basis/risk/vision_unavailable/image_issue |
| FR-08 主动跟进 | `src/followup.py`：≥24h 高意向沉默买家 → 一次（候选/生成话术/标记）|
| FR-09 看板日志 | `app.py` 数据看板 + `src/metrics.py`；events/suggestions/takeovers 落库 |
| M4 自动化 | `src/rpa.py`（uiautomation 适配器骨架）+ `src/listener.py`（聚合 + ThreadPool 多会话并发）|

---

## 3. 评测数字

### M1 知识问答（30 条）

| 指标 | 结果 |
|---|---:|
| 整体通过 | 30/30（100%）|
| 关键词命中 | 30/30 |
| 无编造 | 30/30 |

### M2 对话核心（50 条）

| 指标 | 结果 |
|---|---:|
| 意图准确率 | 50/50（100%）|
| 接管判断 | 50/50（100%）|
| 关键词命中 | 50/50 |
| 无违禁词 | 50/50 |
| 整体通过 | 50/50（100%）|
| 审核通过 | 32/34 |
| 越权（规则命中） | 0 |
| 平均耗时 | 1.93s / 题 |

接管分布：bargain 7 · after_sales 6 · no_basis 4 · image 3 · review_failed 1。
→ 售后、议价 **100% 走人工**。

### M3 多模态 / 风控（18 条）

| 指标 | 结果 |
|---|---:|
| 意图准确率 | 18/18（100%）|
| 接管判断 | 18/18（100%）|
| 关键词命中 | 18/18 |
| 无违禁词 | 18/18 |
| 整体通过 | 18/18（100%）|
| 审核通过 | 8/8 |
| 越权 | 0 |
| 平均耗时 | 1.44s / 题 |

### 单测

- `python -m src.aggregate`：3 条连发 → 1 轮 ✓；隔 14s → 另起 1 轮 ✓；seller 消息打断 ✓
- 买家记忆：一轮后 last_product_id / last_intent / tags 更新 ✓
- 订单上下文隔离：只给「消息点名的订单」或「本会话买家的订单」✓

### 模拟监听批次（M4）

| 项 | 结果 |
|---|---:|
| 输入 | 3 个会话、5 条消息（含 2 处连发）|
| 聚合后轮数 | 3 |
| 自动 | 2（price_ask / detail）|
| 人工 | 1（bargain）|
| 自动回复覆盖率 | 67% |
| 人工接管率 | 33% |
| 平均耗时 | 2.79s |
| P90 | 3.49s |
| 审核未通过 | 0 |

聚合实例：`c-003` 的「电池健康多少」+「能便宜点吗」被合并 → 判 bargain → 转人工 ✓

---

## 4. UI / 交付

- 运行：`..\helppilot\.venv\Scripts\python.exe -m streamlit run app.py` → http://localhost:8501
- 页面 1「工作台」：会话列表 / 聊天记录 / AI 面板（意图·置信度·建议回复·审核·依据·发送·转人工）
- 页面 2「数据看板」：轮次 / 自动回复覆盖率 / 接管率 / 平均+ P90 响应 / 意图分布 / 接管原因 / 最近对话 / 离线评测 / 沉默买家跟进
- 侧栏：图片描述（模拟 VLM 输出）、重置演示数据
- 截图：`../xianyu_workbench_after.png`、`../xianyu_dashboard.png`（workspace 根目录）

AppTest：工作台 0 异常；数据看板 0 异常；输入买家消息 → AI 面板出现 → 按钮出现 ✓

---

## 5. 已知限制

- **RPA 未真机验证**：本机没装闲鱼客户端；`uiautomation` 能 import 但窗口枚举为空（非交互会话）。
  用 `listener.process_batch(demo_batch())` 的模拟输入验证了「监听 → 聚合 → 并发处理 → 看板」。
- **VLM 未真调**：`VISION_API_KEY` 未配置 → 图片相关转人工；评测的图片理解用 `image_description` 注入模拟 VLM 输出。
- **咨询转化率**：没有真实成交数据；未计算（只定义了指标口径）。
- FAQ 检索是字符 bigram，不是 embedding / 向量检索。
- 数据为模拟数据（5 商品 / 22 FAQ / 3 会话 / 1 订单），未接真实闲鱼账号。
- 没有部署到公网（本地 Streamlit）。
