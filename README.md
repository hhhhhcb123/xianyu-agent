# 闲鱼个人卖家智能客服 Agent

> 给闲鱼个人卖家的 AI 客服助理：听得懂连续追问、认得出图片、记得住上下文、该转人工时转人工。

PRD：[docs/PRD.md](docs/PRD.md)（v0.1） · 验收报告：[docs/M5_REPORT.md](docs/M5_REPORT.md) · 网页监听：[docs/WEB_WATCH.md](docs/WEB_WATCH.md)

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

## 真实闲鱼接入：网页端监听（扩展）

已经接通「**Edge 闲鱼网页端 → 读取会话 → 解析 → pipeline → AI 建议 → 网页监听页展示**」。
**只读、只出建议，不会自动发送**。

| 文件 | 做什么 |
|---|---|
| `src/im_web.py` | 解析 Edge 无障碍控件树：联系人 / 商品链接（item_id）/ 对方·我方·系统消息 / 待回复的对方消息 |
| `src/im_web_watch.py` | 单次 ingestion：解析 → 去重 → 商品映射 → `handle_buyer_message` 落库 → 写状态文件 |
| `src/web_state.py` | 状态与映射（`data/web_watch_state.json`、`data/web_mapping.json`，均在本地且被 `.gitignore` 忽略）|
| `tools/edge_dump.ps1` | 用 .NET UIAutomationClient 把 Edge 当前闲鱼页导出成带坐标的 JSON 树 |
| `tools/web_watch.ps1` | 轮询循环：每 4 秒读一次；`tools/start_web_watch.cmd` 可直接双击启动 |
| `app.py` →「网页监听」 | 显示联系人、商品 id、消息、待回复文本、AI 建议；可给联系人指定知识库商品 |

**为什么读取端要放在 PowerShell**：在这台机器上 DSH 启动的 Python 是 Low 完整性级别，读不到 Edge 网页的 UIA 内容；从普通 PowerShell（Medium）先导出控件树，再交给 Python 解析即可。因此监听脚本要用普通 PowerShell 窗口 / 双击 `.cmd` 启动，不要在 Python 里直接起。

**怎么用**

1. Edge 打开并登录 https://www.goofish.com/im ，点开要看的会话，**保持该标签页打开**
2. 双击 `tools\start_web_watch.cmd`（会弹一个 PowerShell 窗口，停在聊天页即可）
3. Streamlit 侧栏选「**网页监听**」，每 3 秒自动刷新
4. 第一次需要在页面上把「当前联系人」选到知识库里的商品 →「保存映射」；监听下一轮会按映射重试

**已验证（本机真实 Edge 闲鱼页）**

- 读取 1 次约 1.2s（205 个节点），比 OCR 快且准
- 解析出联系人、商品 item_id、消息方向（对方 / 我方 / 系统）
- 切换会话后自动跟随；对方最新未回复文本 → 临时数据库里跑通 `handle_buyer_message`（落库 conversation / message / suggestion / event ✓，DeepSeek 审核通过）
- 模拟「待回复 → 未映射 → 映射保存 → 监听恢复」流程

**要注意**

- 只监听 **Edge 当前打开的会话**，切换会话后自动跟随；没点开的会话读不到
- **账号身份要对**：在会话里先确认你是卖家（对方发来的消息才是买家咨询）。本机 ffcc 目前打开的几个会话里 ffcc 是买家，AI 给出的「卖家话术」对这些会话没有业务意义
- 商品映射必须指向**知识库里的真实在售商品**（当前库里还是 5 个演示商品）；否则建议会答非所问
- 不会点击页面、不会发送消息；发消息仍需你在闲鱼网页端手动操作
- 状态文件会保存当前会话最近 25 条消息（可能含敏感内容），只写本地、已被 `.gitignore` 忽略，不要上传 / 外传

> 备选：桌面「闲鱼客服-IM聊天」客户端有 Electron 外壳，UIA 读不到，已做截图 + RapidOCR 解析（`src/im_ocr.py`、`src/im_parse.py`、`requirements-ocr.txt`），但未接入轮询；目前推荐网页端。

---

## 怎么跑

```powershell
cd xianyu-agent
..\helppilot\.venv\Scripts\python.exe -m streamlit run app.py
# http://localhost:8501
# 侧栏：页面 = 工作台 / 网页监听 / 数据看板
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
├─ app.py                      ← 工作台 / 网页监听 / 数据看板
├─ docs/PRD.md  docs/M5_REPORT.md  docs/WEB_WATCH.md
├─ data/  xianyu.db  images/demo.png  eval_m1/m2/m3 csv + results
├─ tools/ edge_dump.ps1  web_watch.ps1  start_web_watch.cmd
├─ src/
│  ├─ config.py  llm.py  db.py  seed.py
│  ├─ knowledge.py  qa.py  eval_m1.py
│  ├─ aggregate.py  intent.py  context.py  reply.py  review.py  pipeline.py  eval_m2.py
│  ├─ vision.py  risk.py  eval_m3.py
│  ├─ service.py  metrics.py  rpa.py  listener.py  followup.py
│  ├─ im_web.py  im_web_watch.py  web_state.py
│  └─ im_ocr.py  im_parse.py
├─ requirements.txt  requirements-ocr.txt
├─ .env.example
└─ README.md
```

## 已知限制

- **网页监听只读当前会话**：不自动切换、不自动发送、未做多会话轮询；仅当前打开的 Edge 会话
- **真实商品知识库未录入**：目前商品 / FAQ 是演示数据，映射到真实会话前要先补真实商品资料
- **桌面客户端 RPA 不适用**：闲鱼客服-IM聊天是 Electron，UIA 读不到；已做 OCR 解析（备选，未接轮询）
- **VLM 未真调**：`VISION_API_KEY` 未配置 → 图片相关转人工；图片理解评测用 `image_description` 模拟 VLM 输出
- **咨询转化率**：没有真实成交数据，未计算
- FAQ 检索是字符 bigram，不是 embedding
- 数据是模拟数据（5 商品 / 22 FAQ / 3 会话 / 1 订单），未接真实闲鱼账号
- 本地 Streamlit，还没有公网部署
