# 部署到 Streamlit Community Cloud（在线演示）

> 目标：把 **Web 工作台 / 网页监听页 / 数据看板** 部署成公网可访问的在线演示。
> 真实闲鱼监听和自动发送依赖 Windows 上的 Edge + UI 自动化，**不会随云端运行**，仍在本机电脑上。

## 部署前已经准备好的改造

- `requirements.txt` 已补齐：`streamlit`、`pandas`、`langgraph`、`requests`
- 首次启动会自动建表；如果数据库为空，会自动写入 5 个演示商品 / 22 条 FAQ / 3 个模拟会话
- 支持 Streamlit Cloud 的 Secrets：在云端设置 `DEEPSEEK_API_KEY`、`APP_USERNAME`、`APP_PASSWORD` 即可
- 本地 `.env` 与云端 `st.secrets` 共用同一套配置读取逻辑
- 登录支持环境变量账号，云端重新部署后账号不会丢

## 部署步骤

### 1. 打开 Streamlit Community Cloud

浏览器打开 https://share.streamlit.io ，用 GitHub 账号登录并授权。
（需要你本人完成 GitHub 登录/授权。）

### 2. 创建应用

点击 **Create app / Deploy an app**，填写：

| 项 | 值 |
|---|---|
| Repository | `hhhhhcb123/xianyu-agent` |
| Branch | `main` |
| Main file path | `app.py` |
| App URL | 例如 `xianyu-agent-demo`（被占用就换一个） |

### 3. 在 Advanced settings → Secrets 粘贴配置

在部署页面的 **Secrets** 里粘贴（把值换成你自己的）：

```toml
DEEPSEEK_API_KEY = "sk-你的DeepSeekKey"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"

APP_USERNAME = "admin"
APP_PASSWORD = "换成一个强密码"
APP_REGISTER_CODE = "设置一个邀请码（可选，建议设置）"
```

可选（图片理解）：

```toml
VISION_API_KEY = "你的视觉模型Key"
VISION_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
VISION_MODEL = "qwen-vl-max"
```

> `APP_USERNAME` + `APP_PASSWORD` 配置后，云端登录页直接用这组账号登录，不再需要首次创建账号。
> 也支持 `APP_PASSWORD_HASH`（PBKDF2 哈希）代替 `APP_PASSWORD`，更安全但需要自行生成哈希。
>
> `APP_REGISTER_CODE` 可选：设置后，新用户在「注册新账号」里必须填写相同邀请码；不设置则任何人都可以注册。公开演示站建议设置，避免陌生人注册消耗 API 额度。

### 4. 点击 Deploy

等待构建完成（首次 1~3 分钟），会得到一个 `https://xxxx.streamlit.app` 链接。
打开后用 `APP_USERNAME` / `APP_PASSWORD` 登录即可查看工作台、数据看板和网页监听页。

## 需要知道的限制

- **免费 Streamlit Cloud 会休眠**：一段时间没人访问会睡眠，第一次重新打开需要等几十秒唤醒
- **云端不是实时闲鱼客服**：真实 Edge 闲鱼监听/自动发送不会在 Linux 云端运行；需要自动客服时仍要在本机 Windows 运行 `tools\web_watch.ps1`
- **数据是临时的**：Streamlit Cloud 文件系统是临时的，SQLite 和演示数据在重启/重新部署后可能重置；这个免费方案适合演示，不适合放长期真实业务数据。要做持久化，需要改接 PostgreSQL/Supabase 等云数据库，并让 Windows 监听端也写同一个数据库
- **API key 放在云端 Secrets**：不要提交 `.env`、`secrets.toml`、`data/auth.json` 到 GitHub；不要外传 key
- **公开链接有成本风险**：建议设置强登录密码并关注 DeepSeek 用量；如不想公开，可以先用 Streamlit Cloud 的 Private app 或换外网访问本机方案
- **注册账号在 Streamlit Cloud 上不持久**：注册用户保存在云端临时文件 `data/auth.json`，应用重启/重新部署后会丢失；Secrets 里的 `APP_USERNAME/APP_PASSWORD` 管理员账号不会丢。要长期保存注册用户需要接外部数据库（如 Supabase/PostgreSQL）
- 不要上传 `data/xianyu.db`、`data/web_watch_state.json`、`.env`、`data/auth.json` 等本地文件

## 常见问题

**页面提示缺少依赖 / ImportError？**
确认 GitHub `main` 分支里的 `requirements.txt` 已经是最新版本（包含 streamlit、pandas、langgraph、requests）。

**登录后又变成首次设置？**
没有在 Secrets 里配置 `APP_USERNAME`/`APP_PASSWORD`，云端磁盘被重置后会丢失本地 `auth.json`。在 Secrets 中配置账号即可。

**新注册的账号重启后登录不了？**
Streamlit Cloud 免费版文件系统是临时的，注册账号会随重启丢失；请使用 Secrets 里的管理员账号，或改为接外部数据库保存用户。

**AI 不回复 / 报 key 错误？**
检查 Secrets 的 `DEEPSEEK_API_KEY` 是否正确、账户是否有额度。

**网页监听页一直显示未运行？**
正常：云端只部署了 Streamlit，真实监听需要在本机 Windows 运行。需要自动监听时在本机 Edge 保持登录，运行 `tools\start_web_watch.cmd`。
