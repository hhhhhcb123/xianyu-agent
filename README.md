# 闲鱼个人卖家智能客服 Agent

> 给闲鱼个人卖家的 AI 客服助理：听得懂连续追问、认得出图片、记得住上下文、该转人工时转人工。

PRD：[docs/PRD.md](docs/PRD.md)（v0.1） · 验收报告：[docs/M5_REPORT.md](docs/M5_REPORT.md)

---

## 当前进度：M1–M5 全部完成 ✅

| 里程碑 | 状态 | 关键结果 |
|---|---|---|
| M1 知识底座 | ✅ | 5 商品 / 22 FAQ / 3 会话；知识问答 30/30 |
| M2 对话核心 | ✅ | 50 条：意图 100% · 接管判断 100% · 越权 0 |
| M3 多模态 + 接管 | ✅ | 18 条：18/18 · 越权 0 · 工作台 UI |
| M4 自动化 & 看板 | ✅ | 模拟监听 3 轮：覆盖率 67% / 接管率 33% / 平均 2.79s |
| M5 评测 & 交付 | ✅ | 报告 + README + 演示脚本 |

### M1 知识底座

- `src/db.py` 9 张表；`src/seed.py` 5 个商品、22 条 FAQ、3 段模拟会话、1 条订单
- `src/knowledge.py` 商品卡 + FAQ 字符 bigram 检索；`src/qa.py` 知识问答 → **30/30**

### M2 对话核心

`src/aggregate.py`（2.5s 连续消息聚合）· `src/intent.py`（9 类意图）· `src/context.py`（商品/FAQ/订单/买家记忆/最近对话）· `src/reply.py`（按意图路由 prompt）· `src/review.py`（规则 + DeepSeek 审核）· `src/pipeline.py`（LangGraph）

### M3 多模态 + 接管

`src/vision.py`（OpenAI 兼容 VLM 接口）· `src/risk.py`（风险词）· `src/pipeline.py` 的 `vision` 节点 + 更多 handoff 原因 · `app.py` 工作台 UI · 深色主题

### M4 自动化 & 看板（本轮）

| 文件 | 做什么 |
|---|---|
| `src/service.py` | 业务服务层：`handle_buyer_message` → 存买家消息 → pipeline → 写 `events(turn)` + `suggestions` + `takeovers` |
| `src/metrics.py` | 看板指标：总轮次 / 自动回复覆盖率 / 接管率 / 平均 & P90 响应 / 意图分布 / 接管原因 / 评测概要 |
| `src/rpa.py` | 闲鱼窗口监听适配器（uiautomation，可 import；本机无闲鱼客户端 → 找不到窗口）|
| `src/listener.py` | 监听循环：`process_batch` = 连续消息聚合 + ThreadPool 多会话并发处理 |
| `src/followup.py` | 沉默买家跟进：≥24h 未活跃 + 高意向/议价中 → 候选 → 生成话术 → 标记（仅一次）|
| `app.py` | 两个页面：**工作台** / **数据看板**；侧栏可重置演示数据 |

**模拟监听批次（M4 验证）**

| 项 | 结果 |
|---|---:|
| 输入 | 3 个会话、5 条消息（含 2 处连发）|
| 聚合后轮数 | 3 |
| 自动 / 人工 | 2 / 1 |
| 自动回复覆盖率 | 67% |
| 人工接管率 | 33% |
| 平均 / P90 响应 | 2.79s / 3.49s |
| 审核未通过 | 0 |

聚合实例：`c-003` 的「电池健康多少」+「能便宜点吗」→ 合并 → 判 bargain → 转人工 ✓

---

## 怎么跑

```powershell
cd xianyu-agent
..\helppilot\.venv\Scripts\python.exe -m streamlit run app.py
# http://localhost:8501
# 侧栏：页面 = 工作台 / 数据看板
```

CLI 评测：

```powershell
..\helppilot\.venv\Scripts\python.exe -m src.seed --force
..\helppilot\.venv\Scripts\python.exe -m src.eval_m1
..\helppilot\.venv\Scripts\python.exe -m src.eval_m2
..\helppilot\.venv\Scripts\python.exe -m src.eval_m3
..\helppilot\.venv\Scripts\python.exe -m src.aggregate
```

M4 模拟监听（会写 events，看板有数据）：

```python
from src.listener import process_batch, demo_batch
process_batch(demo_batch())
```

截图（workspace 根目录）：`../xianyu_workbench_after.png`、`../xianyu_dashboard.png`

## 目录

```
xianyu-agent/
├─ app.py                      ← M4 工作台 + 数据看板
├─ docs/PRD.md  docs/M5_REPORT.md
├─ data/  xianyu.db  images/demo.png  eval_m1/m2/m3 csv + results
├─ src/
│  ├─ config.py  llm.py  db.py  seed.py
│  ├─ knowledge.py  qa.py  eval_m1.py
│  ├─ aggregate.py  intent.py  context.py  reply.py  review.py  pipeline.py  eval_m2.py
│  ├─ vision.py  risk.py  eval_m3.py
│  ├─ service.py  metrics.py  rpa.py  listener.py  followup.py
├─ requirements.txt
├─ .env.example
└─ README.md
```

## 已知限制

- **RPA 未真机验证**：本机没装闲鱼客户端；用 `listener.process_batch(demo_batch())` 模拟输入验证了「监听→聚合→并发→看板」链路
- **VLM 未真调**：`VISION_API_KEY` 未配置 → 图片相关转人工；图片理解评测用 `image_description` 模拟 VLM 输出
- **咨询转化率**：没有真实成交数据，未计算
- FAQ 检索是字符 bigram，不是 embedding
- 数据是模拟数据（5 商品 / 22 FAQ / 3 会话 / 1 订单），未接真实闲鱼账号
- 本地 Streamlit，还没有公网部署
