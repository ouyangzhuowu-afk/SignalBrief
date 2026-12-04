# SignalBrief（信标简报）

> 每天一份高信息密度、跨源交叉印证的深度情报简报——**全主流 AI Agent 通吃，零第三方依赖，开箱即用**。  
> 内置 **44 个实测直连的全球可靠中英文深度信息源**（AI / 科技、宏观财经、出海创业、深度长文与播客），纯 Python 标准库实现，7 秒抓完，**不含任何个人聊天记录或密钥**。

---

## 全平台 / 主流 Agent 一览

无论你平时习惯用哪款 AI，都可以直接拿来就用：

| 你正在用的 AI 工具 | 接入方式 | 日常怎么用 |
| --- | --- | --- |
| **Claude Code** | 原生 Skill + `/signal-brief` / `/briefing` 命令 | 装完后任意目录输入 `/signal-brief`，或在本目录输入 `/briefing` |
| **OpenAI Codex** | 原生 `.agents/skills/signal-brief` + `AGENTS.md` | 打开即识别，直接说“生成今天的 SignalBrief 简报” |
| **WorkBuddy（腾讯）** | 原生 `~/.workbuddy/skills/signal-brief` 自包含技能包 | 装完后直接说“生成今天的 SignalBrief 简报”（或在技能管理中导入） |
| **Antigravity** | 每天 10:00 自动定时 Sidecar + 全局 Skill | 重启后每天上午 **10:00 自动生成并推邮箱**，也可随时手动触发 |
| **豆包 / Kimi / DeepSeek / ChatGPT** | 一键打包器 `run-for-doubao.bat` / `export_for_chat.py` | **双击打包**（7 秒抓完 44 源生成 `.txt`），直接拖进豆包发送秒出深报 |
| **Cursor / Windsurf / CodeBuddy** | 根目录 `AGENTS.md` + 标准 `SKILL.md` | 克隆后用编辑器打开，直接对话让 AI 生成今日简报 |
| **GitHub 云端定时（全自动）** | `.github/workflows/daily-briefing.yml` | Fork 后填 API Key，**关机也能每天 10:00 准点收邮件** |

---

## 先看效果（公开样本产出）

- [2026-12-03 简报样本](outputs/2026-12-03.md)
- [2026-12-04 简报样本](outputs/2026-12-04.md)

---

## 3 分钟快速开始

> 唯一前置条件：电脑已安装 **Python 3.10+**（纯标准库，**不需要 `pip install` 任何包**）。

### 第一步：克隆仓库
```bash
git clone https://github.com/ouyangzhuowu-afk/SignalBrief.git
cd SignalBrief
```

### 第二步：按你常用的工具任选一种（可多选）

#### 1. Claude Code / Codex / WorkBuddy / Antigravity（一键全装）

**Windows（PowerShell）：**
```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```
*(也可只装某一个，例如 `.\install.ps1 -Target claude` / `codex` / `workbuddy` / `antigravity`)*

**macOS / Linux：**
```bash
bash ./install.sh
```
*(也可只装某一个，例如 `bash ./install.sh claude` / `codex` / `workbuddy`)*

安装完成后立刻就能用：
- **Claude Code**：在任意项目里输入 `/signal-brief`（或在本仓库目录输入 `/briefing`）
- **Codex**：直接说「生成今天的 SignalBrief 简报」
- **WorkBuddy**：直接说「生成今天的 SignalBrief 简报」（如需图形化导入，在 WorkBuddy「技能管理 → 本地导入」选择 `~/.workbuddy/skills/signal-brief` 文件夹即可）
- **Antigravity**：重启后每天上午 **10:00（北京时间）** 自动生成并归档到 `Documents\SignalBrief\YYYY-MM-DD.md`

---

#### 2. 豆包 / Kimi / DeepSeek / ChatGPT（网页版 & App 零门槛用法）

这类纯对话 AI 没有本机命令权限，我们专门配了一键打包器：

- **Windows**：直接双击仓库根目录的 **`run-for-doubao.bat`**
- **macOS / Linux**：运行 `python3 scripts/export_for_chat.py --copy`

7 秒后会把过去 24 小时 44 个源的干货和专业编辑指令打包进 `outputs/today_for_chat_YYYY-MM-DD.txt` 并自动打开文件夹。  
**打开豆包（或 Kimi / DeepSeek / ChatGPT），直接把这个 `.txt` 文件拖进对话框发出去，30 秒就能得到同款四栏深度简报！**

> 想在豆包里建一个固定的「每日信标简报」智能体？直接复制 [`prompts/doubao_agent_prompt.md`](prompts/doubao_agent_prompt.md) 里的系统提示词即可。

---

#### 3. GitHub Actions 云端 100% 准点版（关机也每天 10:00 发邮件）

1. 点击本仓库右上角 **Fork** 到你的 GitHub 账号下。
2. 进入你仓库的 `Settings -> Secrets and variables -> Actions -> New repository secret`，添加：

| Secret 名称 | 必填 | 说明 |
| --- | --- | --- |
| `LLM_API_KEY` | 是 | Gemini API Key 或任意 OpenAI 兼容接口（DeepSeek / OpenRouter / OpenAI 等）的 Key |
| `LLM_PROVIDER` | 否 | `gemini`（默认）或 `openai` |
| `LLM_MODEL` | 否 | 默认 `gemini-2.5-pro`（OpenAI 模式可填 `gpt-4o` / `deepseek-chat` 等） |
| `LLM_BASE_URL` | 否 | 仅 OpenAI 兼容中转站需填写（默认 `https://api.openai.com/v1`） |
| `QQMAIL_EMAIL` | 否 | 发件 QQ 邮箱（不填则仅自动归档到你仓库的 `outputs/`） |
| `QQMAIL_AUTH_CODE` | 否 | QQ 邮箱 16 位 SMTP 授权码 |
| `QQMAIL_TO` | 否 | 收件邮箱（默认同 `QQMAIL_EMAIL`） |

3. 进入 **Actions → SignalBrief Daily Cloud Briefing → Run workflow** 即可立即试跑；之后每天北京时间 **10:00** 云端自动跑完并推送邮箱。

---

## （可选）开启本机 QQ 邮箱推送

如果想让本机生成的简报也自动发到邮箱，把 `config/qqmail_config.example.json` 复制一份命名为 `qqmail_config.json`（或直接编辑安装目录里的 `qqmail_config.json`），填入你的 QQ 邮箱和 16 位 SMTP 授权码即可：

```json
{
  "email": "你的QQ号@qq.com",
  "auth_code": "QQ邮箱设置中开启IMAP/SMTP后生成的16位授权码",
  "to_email": "接收简报的邮箱@qq.com"
}
```

---

## 内置 44 个可靠信息源清单

全部收录在 [`config/rss_sources.json`](config/rss_sources.json)，每一条均经过直连实测、带超时重试与正文段优先提取（普通源 900 字、长文源 1200 字）：

- **AI / 科技与硬核工程（20 个）**：量子位、虎嗅APP、极客公园、InfoQ中文、少数派、爱范儿、IT之家、Solidot奇客、NVIDIA Blog、OpenAI News、Google AI Blog、Hugging Face Blog、TechCrunch AI、The Verge AI、Wired AI、WSJ Tech、Ben's Bites、Simon Willison、Hacker News 热门、Ars Technica
- **宏观、政策与全球财经（7 个）**：Bloomberg Markets、WSJ Markets、FT中文网、CNBC Markets、BBC中文、中国新闻网-财经、中国新闻网-时政
- **出海创业、SaaS 与全球商业化（10 个）**：白鲸出海、Product Hunt、Stripe Blog、a16z、Lenny's Newsletter、Y Combinator Blog、SaaStr、Rest of World、Tech in Asia、Not Boring
- **深度长文与精选播客（7 个）**：Stratechery、Import AI、One Useful Thing、MIT Technology Review、The Economist Finance、阮一峰科技周刊、硅谷101

> **如何同步后续新增的优质源？**  
> 在仓库目录运行 `git pull`，再重新运行一次 `install.ps1` / `install.sh` 即可无痛更新（不会覆盖你的邮箱配置）。

---

## 项目结构

```text
SignalBrief/
├── AGENTS.md                        # Codex / Cursor / 通用 Agent 项目级自动指令
├── CLAUDE.md                        # Claude Code 项目级自动指令
├── .claude/commands/briefing.md     # Claude Code /briefing 斜杠命令
├── .agents/skills/signal-brief/     # Codex / Antigravity 项目级自动识别 Skill
├── skills/signal-brief/SKILL.md     # 通用标准 Skill（适配 WorkBuddy / Claude Code / Codex / Antigravity）
├── prompts/doubao_agent_prompt.md   # 豆包 / Kimi 专属智能体系统提示词
├── run-for-doubao.bat               # Windows 豆包一键打包双击脚本
├── install.ps1 / install.sh         # Windows / macOS / Linux 全生态一键安装器
├── config/
│   ├── rss_sources.json             # 44 个实测直连可靠深度信息源
│   ├── qqmail_config.example.json   # QQ 邮箱配置模板
│   └── sidecar.example.json         # Antigravity 每天 10:00 定时任务模板
├── scripts/
│   ├── fetch_briefing.py            # 核心采集器（44 源深度 RSS + 可选本机微信扩展）
│   ├── export_for_chat.py           # 豆包 / Kimi / DeepSeek / ChatGPT 一键打包器
│   ├── generate_briefing_api.py     # 零依赖 API 简报生成器（Gemini / OpenAI 兼容）
│   ├── push_email.py                # Markdown → 响应式 HTML 邮件推送
│   ├── weflow_ensure.py             # 可选 Windows 本机微信扩展自愈模块
│   └── doctor.py                    # 一键体检工具
├── .github/workflows/
│   └── daily-briefing.yml           # GitHub Actions 云端 10:00 定时工作流
└── outputs/                         # 公开脱敏简报样本归档
```
