# SignalBrief（信标简报）

> 每天上午 10:00 自动送达的跨源深度情报简报。  
> 内置 **44 个实测直连、零报错的全球可靠中英文深度信息源**，自动去重、聚类、跨源交叉印证，生成高信息密度四栏简报，并排版为手机友好 HTML 推送到邮箱。

- **零第三方依赖**：纯 Python 标准库实现，不用 `pip install` 任何依赖包。
- **开箱即用**：默认采用**纯可靠公开信息源模式**，不需要配置微信或任何桌面插件，7 秒完成全量采集。
- **双模式可选**：支持 **Windows + Antigravity 本机一键安装（零 API 费用）**，也支持 **GitHub Actions 云端定时（关机也能每天 10:00 准点收邮件）**。
- **隐私安全**：仓库内仅包含公开可靠信息源配置、程序代码与纯公开样本简报，**不含任何个人聊天记录或密钥**。

---

## 先看效果（公开样本产出）

- [2026-12-03 简报样本](outputs/2026-12-03.md)
- [2026-12-04 简报样本](outputs/2026-12-04.md)

---

## 一键安装指南（3 分钟上手）

### 方式一：Windows + Antigravity 本机一键安装（推荐，零额外 API 费用）

#### 第 1 步：准备环境
- Windows 10 / 11 + **Python 3.10+**
- 安装并登录 [Antigravity](https://antigravity.google)

#### 第 2 步：克隆并运行一键安装脚本
打开 PowerShell 执行：

```powershell
git clone https://github.com/ouyangzhuowu-afk/SignalBrief.git
cd SignalBrief
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

脚本会自动完成全部配置（安装目录：`~/.gemini/config/sidecars/signal-brief`，简报归档目录：`Documents\SignalBrief`），并自动运行一次环境自检。

#### 第 3 步：（可选）开启 QQ 邮箱每日推送
打开安装脚本提示创建的 `C:\Users\<你的用户名>\.gemini\config\sidecars\signal-brief\qqmail_config.json`，填入你自己的邮箱信息：

```json
{
  "email": "你的QQ号@qq.com",
  "auth_code": "QQ邮箱设置中开启IMAP/SMTP后生成的16位授权码",
  "to_email": "接收简报的邮箱@qq.com"
}
```

> 不填也可以正常使用，简报会自动保存到 `Documents\SignalBrief\YYYY-MM-DD.md` 并在 Antigravity 对话里直接呈现。

#### 第 4 步：重启 Antigravity
重启后，每天北京时间 **10:00** 自动生成简报。你也可以随时手动测一下采集速度：

```powershell
python "$env:USERPROFILE\.gemini\config\sidecars\signal-brief\fetch_briefing.py" --hours 24 --rss-only
```

> **如何同步后续新增的优质信息源？**  
> 只需在仓库目录执行 `git pull`，再跑一遍 `powershell -ExecutionPolicy Bypass -File .\install.ps1`（不会覆盖你已经填好的 `qqmail_config.json`）。

---

### 方式二：GitHub Actions 云端 100% 准点版（不依赖电脑开机）

希望出差、合盖、关机时邮箱也能每天上午 10:00 准时收到简报，推荐直接用云端模式：

1. 点击本仓库右上角 **Fork**，复制到你自己的 GitHub 账号下。
2. 进入你自己仓库的 `Settings -> Secrets and variables -> Actions -> New repository secret`，添加：

| Secret 名称 | 必填 | 说明 |
| --- | --- | --- |
| `LLM_API_KEY` | 是 | Gemini API Key 或任意 OpenAI 兼容接口（DeepSeek / OpenRouter / OpenAI 等）的 Key |
| `LLM_PROVIDER` | 否 | `gemini`（默认）或 `openai` |
| `LLM_MODEL` | 否 | 默认 `gemini-2.5-pro`（OpenAI 模式可填 `gpt-4o` / `deepseek-chat` 等） |
| `LLM_BASE_URL` | 否 | 仅 OpenAI 兼容中转站需填写（默认 `https://api.openai.com/v1`） |
| `QQMAIL_EMAIL` | 否 | 发件 QQ 邮箱（不填则仅自动归档到你仓库的 `outputs/`） |
| `QQMAIL_AUTH_CODE` | 否 | QQ 邮箱 16 位 SMTP 授权码 |
| `QQMAIL_TO` | 否 | 收件邮箱（默认同 `QQMAIL_EMAIL`） |

3. 进入 **Actions → SignalBrief Daily Cloud Briefing → Run workflow** 即可立即试跑；此后每天北京时间 **10:00** 云端自动抓取 44 源、生成简报、归档并发送邮件。

---

## 内置 44 个可靠信息源清单

全部收录在 [`config/rss_sources.json`](config/rss_sources.json)，每一条均经过直连实测、带超时重试与正文段优先提取（普通源 900 字、长文源 1200 字）：

- **AI / 科技与硬核工程（20 个）**：量子位、虎嗅APP、极客公园、InfoQ中文、少数派、爱范儿、IT之家、Solidot奇客、NVIDIA Blog、OpenAI News、Google AI Blog、Hugging Face Blog、TechCrunch AI、The Verge AI、Wired AI、WSJ Tech、Ben's Bites、Simon Willison、Hacker News 热门、Ars Technica
- **宏观、政策与全球财经（7 个）**：Bloomberg Markets、WSJ Markets、FT中文网、CNBC Markets、BBC中文、中国新闻网-财经、中国新闻网-时政
- **出海创业、SaaS 与全球商业化（10 个）**：白鲸出海、Product Hunt、Stripe Blog、a16z、Lenny's Newsletter、Y Combinator Blog、SaaStr、Rest of World、Tech in Asia、Not Boring
- **深度长文与精选播客（7 个）**：Stratechery、Import AI、One Useful Thing、MIT Technology Review、The Economist Finance、阮一峰科技周刊、硅谷101

> 想增删自己的信息源？直接编辑 `config/rss_sources.json` 即可。

---

## 常用维护命令

```powershell
# 全量体检（实测全部 44 个信息源连通性与本地配置）
python scripts/doctor.py --rss-only

# 仅跑采集器，输出原始聚合 JSON
python scripts/fetch_briefing.py --hours 24 --rss-only --out .latest_raw.json

# 使用大模型 API 独立生成 Markdown 简报
python scripts/generate_briefing_api.py --raw .latest_raw.json --out outputs/today.md

# 单独推送任意一份简报到邮箱
python scripts/push_email.py --file outputs/2026-12-04.md --title "SignalBrief 每日信号简报 · 2026-12-04"
```

---

## 进阶可选：本机微信扩展（默认关闭）

如果你希望在 Windows 本机额外叠加自己授权的本地微信聊天记录（通过 WeFlow-Lite），在安装时加上 `-EnableWeChat` 参数即可：

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -EnableWeChat
```

采集脚本已内置按需拉起、失败自动重试、拉完自动关闭，以及微信未开/WeFlow 异常时自动降级纯 RSS 模式的保护机制。

---

## 项目结构

```text
SignalBrief/
├── config/
│   ├── rss_sources.json             # 44 个实测直连可靠深度信息源
│   ├── qqmail_config.example.json   # QQ 邮箱配置模板
│   └── sidecar.example.json         # Antigravity 每天 10:00 定时任务模板
├── scripts/
│   ├── fetch_briefing.py            # 核心采集器（44 源深度 RSS + 可选本机微信扩展）
│   ├── weflow_ensure.py             # 可选 WeFlow-Lite 自愈与生命周期管理
│   ├── push_email.py                # Markdown → 响应式 HTML 邮件推送
│   ├── generate_briefing_api.py     # 零依赖 API 简报生成器（Gemini / OpenAI 兼容）
│   └── doctor.py                    # 一键体检工具
├── .github/workflows/
│   └── daily-briefing.yml           # GitHub Actions 云端 10:00 定时工作流
├── outputs/                         # 公开脱敏简报样本归档
└── install.ps1                      # Windows 一键安装脚本
```
