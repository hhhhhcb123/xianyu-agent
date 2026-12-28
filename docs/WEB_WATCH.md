# 网页端监听（真实闲鱼接入 · 扩展）

> 目标：把真实闲鱼聊天接进 xianyu-agent 的 pipeline，在 Streamlit 里看到「当前会话 + AI 建议」。
> 现状：**已接通，只读，只出建议，不自动发送**（2026-12-28 本机真实 Edge 闲鱼页验证）。

## 1. 为什么选网页端

| 路径 | 结果 |
|---|---|
| 闲管家-闲鱼工作台 | 只有订单/商品/统计，明确提示读不到聊天 |
| 闲鱼客服-IM聊天 桌面客户端 | Electron，UIA 无障碍树只有 91 字符外壳；改做截图 + RapidOCR（`src/im_ocr.py` + `src/im_parse.py`），约 15.5s/次 |
| **Edge 闲鱼网页端（www.goofish.com/im）** | ✅ Windows UI Automation 能读到完整网页内容；**约 1.2s/次**，文本准确，无 OCR 识别错误 |

## 2. 数据流

```
Edge「聊天_闲鱼」标签页（已登录、已点开会话）
        │  Windows UI Automation（.NET UIAutomationClient）
        ▼
tools/edge_dump.ps1   ──►  .tmp_web/edge_latest.json（控件树，带坐标/深度）
        │  （由 tools/web_watch.ps1 在普通 PowerShell / Medium 完整性下轮询）
        ▼
python -m src.im_web_watch --tree ...
        │  src/im_web.parse_web_chat  ← 联系人 / 商品 item_id / 消息方向 / 待回复文本
        │  去重（同联系人 + 相同待回复签名不重复处理）
        │  data/web_mapping.json：item_id → 联系人 → 默认商品
        ▼
service.handle_buyer_message(conv_id, text) → LangGraph pipeline
        │  （意图 → 上下文 → 生成 → 审核 / 或转人工）
        ▼
data/xianyu.db（conversations / messages / suggestions / takeovers / events）
        +  data/web_watch_state.json（当前快照，供 Streamlit「网页监听」页展示）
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

## 4. 文件清单

| 文件 | 说明 |
|---|---|
| `src/im_web.py` | 找 Edge 窗口 / 调 `edge_dump.ps1` / `parse_web_chat` / `read_web_chat`；CLI：`python -m src.im_web` |
| `src/im_web_watch.py` | 单次 ingestion：`run_once(tree_path, state_path=None, mapping_path=None)`；CLI：`--tree` |
| `src/web_state.py` | `load/save_state`、`load/save_mapping`、`resolve_product`、`conversation_id_for` |
| `tools/edge_dump.ps1` | UIA 导出控件树；`-Hwnd` 省略时自动找打开的 Edge 窗口；输出 UTF-8 JSON |
| `tools/web_watch.ps1` | 轮询循环（默认 4s）：dump → python ingestion；日志一行/轮 |
| `tools/start_web_watch.cmd` | 双击启动上面的循环（UTF-8 代码页） |
| `data/web_mapping.example.json` | 映射模板 |
| `app.py` → `web_watch_page()` | 新页面「网页监听」：状态、联系人、商品、映射下拉、最近 10 条消息、待回复、最近一次 AI 结果；`@st.fragment(run_every="3s")` 自动刷新 |

运行期文件（都在 `.gitignore` 中，不会上传）：

- `data/web_watch_state.json`：当前快照 + 去重标记 + 最近一次处理结果（**含当前会话最近 25 条消息原文，注意隐私**）
- `data/web_mapping.json`：联系人/item_id → 商品 id 的映射
- `.tmp_web/edge_latest.json`：最近一次导出的原始控件树（含当前会话全部可见消息）

## 5. 怎么启动

1. Edge 打开并登录 https://www.goofish.com/im ，点开一个会话，保持标签页打开（可最小化？未验证，建议保持打开）
2. 双击 `tools\start_web_watch.cmd`（或普通 PowerShell：`powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools\web_watch.ps1`）
3. Streamlit（`http://localhost:8501`）侧栏 → **网页监听**
4. 首次使用：在「商品映射」里为当前联系人选择知识库商品 → 保存映射；监听器下一轮（约 4s + 模型耗时）会重试并出 AI 建议

命令行也可单独测一次读取：

```powershell
..\helppilot\.venv\Scripts\python.exe -m src.im_web
```

> 注意：在 DSH 会话里直接 `python -m src.im_web` 会因 Low 完整性读不到 Edge；请用普通 PowerShell 运行 `tools/web_watch.ps1`（它负责读取，Python 只解析文件）。

## 6. 验证记录（2026-12-28）

| 项 | 结果 |
|---|---|
| Edge 窗口 | `聊天_闲鱼 和另外 8 个页面 - 个人 - Microsoft​ Edge`，`windowId 7277208` |
| `edge_dump.ps1` | 约 1.15s，205 个节点（`maxdepth=7`），含坐标、URL |
| `parse_web_chat`（爱鹦鹉的锦希） | 联系人 `爱鹦鹉的锦希`；item_id `1096551100754`；12 条消息（other/self/system 正确）；最后一条为 self → pending 空 |
| 爱酷手游 | 解析出 15 条消息；pending = 对方最后两条（我方最后一条 self 之后） |
| 机器猫电玩 | 列表里只有 1 个无文本的 ListItem（富卡片在 UIA 里无文字）→ 0 条文字消息，状态 waiting（不误判） |
| 临时数据库 + P002 映射 | `handle_buyer_message` 成功：conversation / message / suggestion / event 各写入；intent=other 0.6；审核通过（**仅验证机制，真实会话商品不同，未写入正式库**） |
| 映射 UI | Streamlit 下拉保存 → `data/web_mapping.json` 写入 `{"by_contact":{"爱酷手游":"P002"}}` ✓；测后已清空 |
| 正式库 | 未写入任何 web-* 会话 / 消息（`web msgs: 0`） |

## 7. 已知限制 / 下一步

- **只读当前打开的会话**；不会自动切换会话、不会自动发送。要回消息仍需手动在闲鱼网页端发送
- **账号身份**：本机测试账号 ffcc 当前打开的会话里，ffcc 多数是买家（右侧），左侧对方是卖家客服；这类会话不适合用卖家话术。请切换到「你是卖家、对方是买家」的会话使用
- **商品知识库**：现有 5 个演示商品与真实会话商品不一致；映射必须选真实在售商品（需先把真实商品/FAQ 录进 db）
- **图片**：UIA 能感知「图片」字样但拿不到图片内容；遇到图片 pending 直接标人工（`image_pending`）
- **富卡片**：部分系统/活动卡片在 UIA 里没有文本（如机器猫电玩只有空 ListItem），会跳过
- **单窗口**：自动找第一个标题含「闲鱼」的 Edge 窗口；多 Edge 窗口时用 `-Hwnd` 指定
- 自动发送（可选、需谨慎）：尚未做；属于代发消息，建议保留人工确认
