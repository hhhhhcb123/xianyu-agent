# 闲鱼个人卖家智能客服 Agent

> 给闲鱼个人卖家的 AI 客服助理：听得懂连续追问、认得出图片、记得住上下文、该转人工时转人工。

PRD：[docs/PRD.md](docs/PRD.md)（v0.1） · 验收报告：[docs/M5_REPORT.md](docs/M5_REPORT.md) · 网页监听：[docs/WEB_WATCH.md](docs/WEB_WATCH.md) · 在线部署：[docs/DEPLOY_STREAMLIT.md](docs/DEPLOY_STREAMLIT.md)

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

已经接通「**Edge 闲鱼网页端 → 自动轮询多个会话 → 解析 → pipeline → AI 建议 → 网页监听页展示 →（可选）自动发送**」。
**多会话轮询和自动发送都已完成；自动发送开关默认关闭，在「网页监听」页手动打开才会真实点「发送」。**

| 文件 | 做什么 |
|---|---|
| `src/im_web.py` | 解析 Edge 无障碍控件树：联系人 / 商品链接（item_id）/ 对方·我方·系统消息 / 待回复的对方消息 |
| `src/im_web_watch.py` | 单次 ingestion：解析 → 去重 → 商品映射 → `handle_buyer_message` 落库；`--record-send` 记录自动发送结果（成功写 seller 消息 + `auto_sent` 事件）|
| `src/web_state.py` | 状态、映射、自动发送设置、轮询进度（`data/web_watch_state.json`、`data/web_mapping.json`、`data/web_settings.json`、`data/web_scan_state.json`，均在本地且被 `.gitignore` 忽略）|
| `tools/edge_dump.ps1` | 用 .NET UIAutomationClient 把 Edge 当前闲鱼页导出成带坐标的 JSON 树 |
| `tools/edge_lib.ps1` | UIA 辅助库：找 Edge 窗口 / 文档、会话列表、当前聊天联系人、消息输入框、发送按钮、最小化检测 |
| `tools/web_watch.ps1` | 多会话轮询主循环：用 UIA Invoke 切换侧栏会话 → 读屏 → 调 Python；开启自动发送后核对联系人并发送；Edge 最小化时自动暂停。`tools/start_web_watch.cmd` 可直接双击启动 |
| `app.py` →「网页监听」 | 显示多会话轮询进度、自动发送开关、联系人、商品 id、消息、待回复文本、AI 建议与自动发送记录；可给联系人指定知识库商品 |

**为什么读取端要放在 PowerShell**：在这台机器上 DSH 启动的 Python 是 Low 完整性级别，读不到 Edge 网页的 UIA 内容；从普通 PowerShell（Medium）先导出控件树，再交给 Python 解析即可。因此监听脚本要用普通 PowerShell 窗口 / 双击 `.cmd` 启动，不要在 Python 里直接起。

**怎么用**

1. Edge 打开并登录 https://www.goofish.com/im ，**把左侧会话列表滚到最上面**，保持标签页打开、窗口不要最小化
2. 双击 `tools\start_web_watch.cmd`（会弹一个 PowerShell 窗口；多会话轮询会自动切换会话，运行期间尽量不要同时在 Edge 里手动聊天）
3. Streamlit 侧栏选「**网页监听**」，每 3 秒自动刷新
4. 第一次在页面「🗂️ 商品映射」区域选择「会话（联系人）→ 知识库商品」→「保存映射」；监听下一轮会按映射重试（映射编辑区独立于自动刷新，不会跟着轮询切换联系人而跳动）
5. 要真正自动发消息：在页面上打开「🔐 自动发送 AI 建议回复」开关（默认关闭）。只有 AI 判定可自动回复的消息才会发送；需人工接管 / 图片 / 未映射 / 输入框已有草稿时不会发送

**已验证（本机真实 Edge 闲鱼页）**

- 读取 1 次约 1.2s（205 个节点），比 OCR 快且准
- 解析出联系人、商品 item_id、消息方向（对方 / 我方 / 系统）
- **多会话轮询**：从侧栏顶部开始一轮扫描 8 个完整可见会话，约 20 秒，全部切换并解析成功；侧栏滚动/虚拟列表场景已修复（只对完整可见行 Invoke，每次切换前重新定位）
- 切换会话后自动跟随；对方最新未回复文本 → 临时数据库里跑通 `handle_buyer_message`（落库 conversation / message / suggestion / event ✓）
- 自动发送决策：合成脱敏测试树 + P002 映射 → 判为 detail、可自动回复 → 生成 pending_send → 模拟 UIA 发送成功 → 写入 seller 消息 / `auto_sent` 事件 / suggestion 状态 `auto_sent` ✓
- 安全保护：当前真实消息被判为图片/需人工时不会发；未映射时不调用 AI；Edge 最小化时暂停轮询
- 映射 UI / 自动发送开关点击后写入 `data/web_settings.json` ✓（测试后已恢复关闭）

**要注意**

- 多会话轮询只扫描**侧栏当前完整可见的会话**（约 8 个）；侧栏下方的会话不会主动滚动去读。新消息会把会话顶到最上面，所以从顶部启动监听能覆盖活跃会话；请把侧栏滚到顶部再启动
- 运行期间页面会自动切换会话，**尽量不要同时手动操作同一个 Edge 窗口**；把 Edge 最小化会自动暂停
- **账号身份要对**：在会话里先确认你是卖家（对方发来的消息才是买家咨询）。本机 ffcc 目前打开的几个会话里 ffcc 是买家，AI 给出的「卖家话术」对这些会话没有业务意义
- 商品映射必须指向**知识库里的真实在售商品**（当前库里还是 5 个演示商品）；否则建议会答非所问
- 自动发送默认关闭；开启后只对可自动回复类发送，需要人工接管的不发。发送前会核对当前联系人、要求输入框为空；发送失败不会自动重试（避免重复发）
- 自动发送目前**尚未在真实会话上点击验证**（实现已完成，UIA 输入/启用发送按钮已验证；真实验证需要你确认一个会话和一条测试消息）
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

## 登录

首次打开 `http://localhost:8501` 会先进入登录页，可在「注册新账号」里创建第一个账号（用户名 2~32 位、密码至少 8 位）；之后可以继续注册更多账号，或直接用已有账号登录。

- 密码用 PBKDF2-SHA256 加盐哈希保存在 `data/auth.json`，**不保存明文**；该文件已被 `.gitignore` 忽略，不会上传 GitHub 或打进源码包
- 登录后侧栏显示当前用户，可点「🚪 退出登录」
- 当前支持多个本地账号，保存在同一个 `data/auth.json`；忘记密码 / 想清空所有本地账号：删除 `data/auth.json` 后刷新重新注册
- 可以用环境变量 `APP_REGISTER_CODE` 设置注册邀请码；设置后注册必须填写，未设置则开放注册
- 云端还可用 `APP_USERNAME` + `APP_PASSWORD`（或 `APP_PASSWORD_HASH`）配置一个始终可用的管理员账号，与本地注册账号共存
- 这是单机/演示用的账号门禁，所有账号权限相同；要公网正式多人使用，还需要 HTTPS、限流、权限分级或接 SSO

## 在线演示部署（Streamlit Community Cloud）

详细步骤见 [docs/DEPLOY_STREAMLIT.md](docs/DEPLOY_STREAMLIT.md)。要点：

- 仓库：`hhhhhcb123/xianyu-agent`，Branch `main`，Main file `app.py`
- 在 Streamlit Cloud 的 Secrets 里配置 `DEEPSEEK_API_KEY`，以及登录账号 `APP_USERNAME` + `APP_PASSWORD`；建议同时配置 `APP_REGISTER_CODE` 作为注册邀请码
- 首次启动会自动建表并写入演示数据；云端 SQLite 是临时的，重启/重新部署会复位，适合演示
- **真实闲鱼监听/自动发送不在云端运行**，仍依赖本机 Windows + Edge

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
├─ docs/PRD.md  docs/M5_REPORT.md  docs/WEB_WATCH.md  docs/DEPLOY_STREAMLIT.md
├─ data/  xianyu.db  images/demo.png  eval_m1/m2/m3 csv + results
├─ tools/ edge_dump.ps1  edge_lib.ps1  web_watch.ps1  start_web_watch.cmd
├─ src/
│  ├─ config.py  llm.py  db.py  seed.py
│  ├─ auth.py
│  ├─ bootstrap.py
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

- **多会话轮询范围**：仅侧栏当前完整可见的会话（约 8 个）；不主动滚动侧栏，不扫描未加载的会话；Edge 最小化时暂停
- **真实商品知识库未录入**：目前商品 / FAQ 是演示数据，映射到真实会话前要先补真实商品资料
- **桌面客户端 RPA 不适用**：闲鱼客服-IM聊天是 Electron，UIA 读不到；已做 OCR 解析（备选，未接轮询）
- **VLM 未真调**：`VISION_API_KEY` 未配置 → 图片相关转人工；图片理解评测用 `image_description` 模拟 VLM 输出
- **咨询转化率**：没有真实成交数据，未计算
- FAQ 检索是字符 bigram，不是 embedding
- **登录/注册**：支持本地多账号（密码哈希存 `data/auth.json`），但所有账号权限相同，不是多角色权限系统；云端注册账号不持久（重启/重新部署会丢失），持久账号需要接外部数据库
- **Streamlit Cloud 演示数据是临时的**：云端 SQLite / 本地账号文件不持久；需要长期保存数据时改用云数据库（PostgreSQL/Supabase 等），或部署到带持久磁盘的服务器
- 数据是模拟数据（5 商品 / 22 FAQ / 3 会话 / 1 订单），未接真实闲鱼账号
- 本地 Streamlit，还没有公网部署
