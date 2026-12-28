# 网页端监听（真实闲鱼接入 · 扩展）

> 目标：把真实闲鱼聊天接进 xianyu-agent 的 pipeline，在 Streamlit 里看到「会话 + AI 建议」。
> 现状（2026-12-28）：**多会话轮询已完成；自动发送已完成并默认关闭（页面开关开启后才会真实点击「发送」）。**

## 1. 为什么选网页端

| 路径 | 结果 |
|---|---|
| 闲管家-闲鱼工作台 | 只有订单/商品/统计，明确提示读不到聊天 |
| 闲鱼客服-IM聊天 桌面客户端 | Electron，UIA 无障碍树只有 91 字符外壳；改做截图 + RapidOCR（`src/im_ocr.py` + `src/im_parse.py`），约 15.5s/次 |
| **Edge 闲鱼网页端（www.goofish.com/im）** | ✅ Windows UI Automation 能读到完整网页内容；**约 1.2s/次**，文本准确，无 OCR 识别错误 |

## 2. 数据流

```
Edge「聊天_闲鱼」标签页（已登录）
        │  Windows UI Automation（.NET UIAutomationClient）
        │  由 tools/web_watch.ps1 在普通 PowerShell / Medium 完整性下运行
        │
        ├─ 读侧栏会话行（只取完整可见行）→ UIA Invoke 切换到下一个会话
        │
        ├─ tools/edge_dump.ps1 ──► .tmp_web/edge_latest.json（控件树）
        │        ▼
        │   python -m src.im_web_watch --tree ...
        │        │  src/im_web.parse_web_chat：联系人 / 商品 item_id / 消息方向 / 待回复文本
        │        │  去重（同联系人 + 相同待回复签名不重复处理）
        │        │  data/web_mapping.json：item_id → 联系人 → 默认商品
        │        ▼
        │   service.handle_buyer_message(conv_id, text) → LangGraph pipeline
        │        │（意图 → 上下文 → 生成 → 审核 / 或转人工）
        │        ▼
        │   data/xianyu.db（conversations / messages / suggestions / takeovers / events）
        │        + data/web_watch_state.json（当前快照，供「网页监听」页展示）
        │
        └─ 若 data/web_settings.json 的 auto_send=true，且本次 AI 结果为
           needs_human=false：PowerShell 用 UIA 写入回复并点击「发送」；
           随后调用 `python -m src.im_web_watch --record-send <result.json>`
           记录 seller 消息 / auto_sent 事件 / suggestion 状态 auto_sent
```

### 为什么读取端是 PowerShell

本机实测：DSH 里启动的 Python 进程是 **Low 完整性级别**（`S-1-16-4096`），它直接调 `uiautomation` / `comtypes` / 子进程 PowerShell 都读不到 Edge 网页的 UIA 内容（只有窗口外壳）；而普通 PowerShell 是 **Medium**（`S-1-16-8192`），用 .NET `UIAutomationClient` 可以读到完整控件树。所以：

- `tools/web_watch.ps1` 必须从 **普通 PowerShell 窗口** / 双击 `start_web_watch.cmd` 启动（不要从 Python 里启动）
- Python 只负责解析 JSON、调用 pipeline、写文件/数据库（这些它都能做）

## 3. 解析规则（基于真实页面结构）

- **聊天面板**：包含「请输入消息，按Enter键发送或点击发送按钮发送」输入框的那块区域
- **联系人**：面板顶部第一段非空 Text；紧跟着的 `(` + `别***6` + `)` 是脱敏小段，拼成 `contact_display`
- **商品**：面板顶部指向 `/item?id=…` 的 Hyperlink，取 ValuePattern 的 URL → `item_id`；名称含「¥价格 含运费… 地区」
- **消息**：面板内 List 下的 ListItem，按**直接子节点顺序**判断方向：

| 直接子节点 | 判定 | speaker |
|---|---|---|
| `Image` 在前，`Group` 在后 | 左侧（对方/联系人） | `other` |
| `Group` 在前，`Image` 在后 | 右侧（我方/当前登录账号） | `self` |
| 没有 Image，或文本段多于 1 段（系统提示、订单卡片） | 系统 | `system` |

- 文本节点中排除 `已读` / `未读` 回执；`图片` 标成 `kind=image`（遇到图片待回复则标为需要人工，不调用 AI）
- **待回复**：从最新消息往前扫，跳过 system，直到遇到 self；其间连续的 other 文本按时间顺序组成 `pending_texts`（即对方最后一段还没被我方回复的话）

## 4. 多会话轮询（PowerShell）

- 侧栏是**虚拟列表**：滚动后会重新渲染行元素；对屏幕外的行 Invoke 会点到错误会话。
- 现在的策略：
  1. 每轮只取侧栏中**完整可见**的会话行（约 8 个，排除「通知消息」），不主动滚动侧栏
  2. 逐个处理；**每次切换前重新读取侧栏**，确认目标行仍然加载且完整可见后再 `Invoke`
  3. 切换后反复读取聊天面板头部联系人，确认等于目标联系人后才处理
  4. 侧栏下方未加载的会话不扫；新消息会把会话顶到最上，所以从侧栏顶部启动即可覆盖活跃会话
  5. Edge 窗口**最小化时自动暂停**（不会强行切换窗口/会话），窗口恢复后继续
- 一轮 8 个会话实测约 20 秒（含每次 dump + Python 解析；无 AI 调用时）；每轮结束后休眠 `IntervalSec`（默认 2s）
- `-Single` 参数可退回「只监听当前打开的会话」；`-MaxConversations N` 可限制每轮处理的会话数；`-MaxCycles N` 便于测试

## 5. 自动发送（默认关闭）

### 开关

- 页面「网页监听」顶部的 `🔐 自动发送 AI 建议回复` 开关，写入 `data/web_settings.json`：`{"auto_send": true/false, "max_conversations": 10}`
- 默认 **false**（只出建议）。PowerShell 在每次发送前会再读一次该文件，开关关闭则不发送
- 只有 AI 结果 `needs_human == false`（且审核未失败、回复非空）才生成待发送消息；需人工接管 / 图片 / 议价 / 售后 / 未映射商品 / 低置信度等都不会发送

### 发送流程与保护

1. Python ingestion 生成 `state["pending_send"]`（联系人、会话、签名、回复、suggestion_id）
2. PowerShell 在发送前用 UIA 重新读取当前聊天面板：
   - 当前聊天头部联系人必须等于待发送联系人，否则中止（`contact_mismatch`）
   - 消息输入框必须是空（忽略 U+FFFC 占位符），已有草稿则中止（`input_not_empty`），不覆盖用户输入
3. `ValuePattern.SetValue(reply)` 写入回复 → 等待「发 送」按钮变为可用（最长 4s）
4. `InvokePattern.Invoke()` 点击发送 → 轮询输入框是否清空（最长 4s）→ 清空则视为成功，否则 `send_unconfirmed`
5. PowerShell 把结果写入 `.tmp_web/send_result.json`，调用 `python -m src.im_web_watch --record-send`
6. Python 成功时：写 `messages(role=seller)`、`events(type=auto_sent)`、`suggestions.status=auto_sent`，更新 `state["sends"]` / `state["last_send"]` / 本会话结果 `sent=true`；失败时：写 `auto_send_failed` 事件、suggestion 状态 `send_failed`
7. **发送失败不会自动重试**（避免重复发消息）；失败原因会显示在「网页监听」页，需人工处理
8. 发送成功记录 `sends` 最多保留最近 50 条；状态文件含最近消息原文（本地、gitignore，注意隐私）

### 需要人工确认的安全边界

- 本功能会以你的账号在真实闲鱼会话中发送消息；请只对**你是卖家、且商品映射正确**的会话开启
- 运行多会话轮询时页面会自动切换会话；期间尽量不要同时手动操作同一个 Edge 窗口
- 打开会话可能把对方消息标为已读（页面行为），这是轮询的副作用
- 自动发送未在真实会话上做过「点击发送」验证（代码路径已实现，UIA 写入/按钮启用/联系人校验已验证；真正验证需用户确认目标会话和测试内容）

## 6. 文件清单

| 文件 | 说明 |
|---|---|
| `src/im_web.py` | 找 Edge 窗口 / 调 `edge_dump.ps1` / `parse_web_chat` / `read_web_chat`；CLI：`python -m src.im_web` |
| `src/im_web_watch.py` | `run_once(tree, state, mapping)`：解析 → AI → 待发送指令；`record_send(result, state)`：记录发送结果；CLI：`--tree` / `--record-send` |
| `src/web_state.py` | 状态、映射、设置、轮询进度读写；`SETTINGS_PATH` / `SCAN_PATH` |
| `tools/edge_dump.ps1` | UIA 导出控件树；`-Hwnd` 省略时自动找打开的 Edge 窗口；输出 UTF-8 JSON |
| `tools/edge_lib.ps1` | UIA 辅助函数：窗口/文档、侧栏行、当前聊天上下文（联系人/输入框/发送按钮）、最小化检测 |
| `tools/web_watch.ps1` | 多会话轮询 / 发送主循环（默认 multi，`-Single` 单会话） |
| `tools/start_web_watch.cmd` | 双击启动上面的循环（UTF-8 代码页） |
| `data/web_mapping.example.json` | 映射模板 |
| `app.py` → `web_watch_page()` | 「网页监听」页：自动发送开关、**独立的商品映射编辑区（会话 → 商品，不跟随轮询刷新）**、轮询进度、状态、联系人、最近 10 条消息、待回复、AI 结果、发送记录；实时部分用 `@st.fragment(run_every="3s")` 自动刷新 |

运行期文件（都在 `.gitignore` 中，不会上传）：

- `data/web_watch_state.json`：当前快照 + 去重标记 + 每个会话最近一次 AI 结果 + 发送记录（**含最近消息原文，注意隐私**）
- `data/web_mapping.json`：联系人/item_id → 商品 id 的映射
- `data/web_settings.json`：`auto_send` 设置
- `data/web_scan_state.json`：多会话轮询进度（cycle / index / total / names）
- `.tmp_web/edge_latest.json`：最近一次导出的原始控件树（含当前会话全部可见消息）
- `.tmp_web/send_result.json`：最近一次自动发送结果（临时）

## 7. 怎么启动

1. Edge 打开并登录 https://www.goofish.com/im ，**把左侧会话侧栏滚到最上面**，保持标签页打开、窗口不要最小化
2. 双击 `tools\start_web_watch.cmd`（或普通 PowerShell：`powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools\web_watch.ps1`）
3. Streamlit（`http://localhost:8501`）侧栏 → **网页监听**
4. 首次使用：在「🗂️ 商品映射」区域选择「会话（联系人）→ 知识库商品」→ 保存映射；监听器下一轮会重试并出 AI 建议（该编辑区独立于自动刷新，不会因轮询切换联系人而跳动）
5. 需要自动发送时，打开页面上方「自动发送 AI 建议回复」开关（默认关闭）

命令行也可单独测一次读取：

```powershell
..\helppilot\.venv\Scripts\python.exe -m src.im_web
```

> 注意：在 DSH 会话里直接 `python -m src.im_web` 会因 Low 完整性读不到 Edge；请用普通 PowerShell 运行 `tools/web_watch.ps1`（它负责读取，Python 只解析文件）。

## 8. 验证记录（2026-12-28）

| 项 | 结果 |
|---|---|
| Edge 窗口 | `聊天_闲鱼 和另外 8 个页面 - 个人 - Microsoft​ Edge`，`windowId 7277208` |
| `edge_dump.ps1` | 约 1.15s，205 个节点（`maxdepth=7`），含坐标、URL |
| `parse_web_chat`（爱鹦鹉的锦希） | 联系人 `爱鹦鹉的锦希`；item_id `1096551100754`；12 条消息（other/self/system 正确） |
| 爱酷手游 | 解析出 15+ 条消息；pending = 对方最后两条（我方最后一条 self 之后）→ 被判为图片/需人工 → 不自动发送 |
| 机器猫电玩 | 只有 1 个无文本 ListItem（富卡片）→ 0 条文字消息，状态 waiting（不误判） |
| 多会话轮询（修复后） | 从侧栏顶部一轮扫描 **8 个完整可见会话**，约 **20s**，全部切换/解析成功，无 skip |
| 轮询修复 | 只对完整可见行 Invoke；每次切换前重新读侧栏；侧栏虚拟滚动导致的错点问题已修复 |
| Edge 最小化 | 自动暂停，日志输出 `Edge is minimized; waiting`，不切换会话 |
| 自动发送正向路径（临时 DB + 合成脱敏控件树 + P002） | `intent=detail`，`needs_human=false`，`review_pass=true` → 生成 `pending_send` → 模拟发送成功 → DB 写入 seller 消息 / `auto_sent` 事件 / suggestion `auto_sent`；状态 `pending_texts=[]`、`last_send.ok=true` |
| 自动发送拦截 | 真实消息被判图片/需人工 → `pending_send` 为空；未映射商品 → `unmapped` 不调用 AI |
| UIA 发送前验证（cua SetValue） | 写入聊天输入框后「发 送」按钮从 `disabled` 变为可用；清空后重新禁用（未点击发送） |
| 自动发送开关 | 页面开关写入 `data/web_settings.json`（测后已恢复 `auto_send=false`） |
| 正式库 | 未写入任何 web-* 会话 / 消息（测试用临时 DB 副本） |

## 9. 已知限制 / 下一步

- **多会话范围**：仅侧栏当前完整可见的会话（约 8 个）；不主动滚动侧栏、不扫未加载的会话；新消息会把会话顶上来，建议侧栏滚到顶部再启动
- **最小化暂停**：Edge 最小化时多会话轮询暂停（避免后台干扰）；恢复后继续
- **轮询副作用**：自动切换会话可能把消息标为已读；运行期间不要同时手动操作同一 Edge 窗口
- **账号身份**：本机测试账号 ffcc 当前打开的会话里 ffcc 多数是买家；这类会话不适合用卖家话术
- **商品知识库**：现有 5 个演示商品与真实会话商品不一致；映射必须选真实在售商品（需先把真实商品/FAQ 录进 db）
- **自动发送**：默认关闭；只对 `needs_human=false` 的 AI 结果发送；失败不自动重试；真实点击发送尚未做端到端验证（需人工确认目标与测试内容）
- **图片**：UIA 能感知「图片」字样但拿不到图片内容；遇到图片 pending 直接标人工
- **富卡片**：部分系统/活动卡片在 UIA 里没有文本（如机器猫电玩只有空 ListItem），会跳过
- **单窗口**：自动找第一个标题含「闲鱼」的 Edge 窗口；多 Edge 窗口时用 `-Hwnd` 指定
