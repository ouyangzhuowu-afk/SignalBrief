# SignalBrief（信标简报）

> 每天一份高信息密度、跨源交叉印证的深度情报简报——**全主流 AI Agent 通吃，零第三方依赖，开箱即用**。  
> 内置 **50 个公开信息源及 25 个免登录公众号**（含 36氪、晚点LatePost、晚点聊、第一财经、华尔街见闻、知识分子等官方源，覆盖 AI / 科技、宏观财经、出海创业、深度长文与播客），支持通过本地私有 `rss_sources.local.json` 自动合并 **WeWe-RSS 微信公众号订阅**，纯 Python 标准库实现，**不含任何个人聊天记录或密钥**。

---

> **懒得自己折腾？** 订阅后，每天上午 10:00 起将完整版（50 个公开直连源 + 25 个免登录公众号）同步直推到你邮箱。

---

## 全平台 / 主流 Agent 一览

无论你平时习惯用哪款 AI，都可以直接拿来就用：

| 你正在用的 AI 工具 | 接入方式 | 日常怎么用 |
| --- | --- | --- |
| **Claude Code** | 原生 Skill + `/signal-brief` / `/briefing` 命令 | 装完后任意目录输入 `/signal-brief`，或在本目录输入 `/briefing` |
| **OpenAI Codex** | 原生 `.agents/skills/signal-brief` + `AGENTS.md` | 打开即识别，直接说“生成今天的 SignalBrief 简报” |
| **WorkBuddy（腾讯）** | 原生 `~/.workbuddy/skills/signal-brief` 自包含技能包 | 装完后直接说“生成今天的 SignalBrief 简报”（或在技能管理中导入） |
| **Antigravity** | 每天 10:00 自动定时 Sidecar + 全局 Skill | 重启后每天上午 **10:00 自动生成并推邮箱**，也可随时手动触发 |
| **豆包 / Kimi / DeepSeek / ChatGPT** | 一键打包器 `run-for-doubao.bat` / `export_for_chat.py` | **双击打包**（9 秒抓完 50 源生成 `.txt`），直接拖进豆包发送秒出深报 |
| **Cursor / Windsurf / CodeBuddy** | 根目录 `AGENTS.md` + 标准 `SKILL.md` | 克隆后用编辑器打开，直接对话让 AI 生成今日简报 |
| **GitHub 云端定时（全自动）** | `.github/workflows/daily-briefing.yml` | Fork 后填 API Key，**北京时间每天 10:00 计划启动** |

---

## 先看效果（公开样本产出）

- [2026-12-03 简报样本](outputs/2026-12-03.md)
- [2026-12-04 简报样本](outputs/2026-12-04.md)
- [2026-12-05 简报样本](outputs/2026-12-05.md)
- [2026-12-06 简报样本](outputs/2026-12-06.md)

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

9 秒后会把过去 24 小时 50 个源的干货和专业编辑指令打包进 `outputs/today_for_chat_YYYY-MM-DD.txt` 并自动打开文件夹。  
**打开豆包（或 Kimi / DeepSeek / ChatGPT），直接把这个 `.txt` 文件拖进对话框发出去，30 秒就能得到同款四栏深度简报！**

> 想在豆包里建一个固定的「每日信标简报」智能体？直接复制 [`prompts/doubao_agent_prompt.md`](prompts/doubao_agent_prompt.md) 里的系统提示词即可。

---

#### 3. GitHub Actions 云端双刊（北京时间 10:00）

1. 点击本仓库右上角 **Fork** 到你的 GitHub 账号下。
2. 进入你仓库的 `Settings -> Secrets and variables -> Actions -> New repository secret`，添加：

| Secret 名称 | 必填 | 说明 |
| --- | --- | --- |
| `LLM_API_KEY` | 深度生成时需要 | Gemini API Key 或任意 OpenAI 兼容接口（DeepSeek / OpenRouter / OpenAI 等）的 Key |
| `LLM_PROVIDER` | 否 | `gemini`（默认）或 `openai` |
| `LLM_MODEL` | 否 | 默认 `gemini-2.5-pro`（OpenAI 模式可填 `gpt-4o` / `deepseek-chat` 等） |
| `LLM_BASE_URL` | 否 | 仅 OpenAI 兼容中转站需填写（默认 `https://api.openai.com/v1`） |
| `QQMAIL_EMAIL` | 否 | 发件 QQ 邮箱（发送时必填） |
| `QQMAIL_AUTH_CODE` | 否 | QQ 邮箱 16 位 SMTP 授权码 |
| `QQMAIL_TO` | 否 | 直接收件邮箱，云端投递需配置直接收件人或密送名单 |
| `QQMAIL_BCC` | 否 | 私密密送订阅名单，切勿写入仓库 |
| `QQMAIL_EXCLUDE` | 否 | 两刊都排除的地址，优先于直接和密送名单 |

3. 进入 **Actions → SignalBrief Daily Cloud Briefing → Run workflow**，保留默认的 `check_only` 勾选可检查两刊人数、QQ 邮箱 TLS 登录和信源，不归档或发信。只检查邮箱请运行 **SignalBrief SMTP preflight**。投递时至少提供一个明确的直接或密送地址，云端不会自动把发件人列为收件人。

**智库刊如何核实正文**　27 家机构的订阅源用于寻找线索。官网正文与同域研究报告独立采集，按原始发布日期区分当日与背景。成稿需交代方法、关键数字和局限，直达原文。缺少正文的索引不能充当研究。PDF 读取可选用环境已有的 pdftotext 或 pypdf。

**当前双刊流程见 [运行与交接说明](OPERATIONS.md)**。ChatGPT 云端编辑任务在北京时间 09:40 启动，检查 50 个公开源、25 个免登录公众号和独立的 27 家智库。两刊成稿提交后触发投递，最早 10:00 发送，另有 10:00 和 10:35 定时检查。两刊独立记录结果，已受理、部分拒收和结果不明的刊物都不会自动重发。GitHub 排队可能造成延迟。云端任务用既有账号额度编写正文并同步 Drive。GitHub Actions 的独立模型接口为可选后备，缺稿时不会改发链接清单。Fork 不会复制云端定时任务、Drive 连接或密送名单。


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

## 内置 50 个可靠信息源 + 微信公众号两层补齐

### 第一层：内置 50 个免维护公开直连源

全部收录在 [`config/rss_sources.json`](config/rss_sources.json)，每一条均经过直连实测、带超时重试与正文段优先提取（普通源 900 字、长文源 1200 字）：

- **AI / 科技与硬核工程（21 个）**：量子位、**36氪**、虎嗅APP、极客公园、InfoQ中文、少数派、爱范儿、IT之家、Solidot奇客、NVIDIA Blog、OpenAI News、Google AI Blog、Hugging Face Blog、TechCrunch AI、The Verge AI、Wired AI、WSJ Tech、Ben's Bites、Simon Willison、Hacker News 热门、Ars Technica
- **宏观、政策与全球财经（9 个）**：Bloomberg Markets、WSJ Markets、FT中文网、CNBC Markets、BBC中文、**第一财经**、**华尔街见闻**、中国新闻网-财经、中国新闻网-时政
- **出海创业、SaaS 与全球商业化（10 个）**：白鲸出海、Product Hunt、Stripe Blog、a16z、Lenny's Newsletter、Y Combinator Blog、SaaStr、Rest of World、Tech in Asia、Not Boring
- **深度长文与精选播客（10 个）**：Stratechery、Import AI、One Useful Thing、MIT Technology Review、The Economist Finance、阮一峰科技周刊、**晚点LatePost**、**晚点聊 LateTalk**、**知识分子**、硅谷101

### 第二层（默认启用）

[免登录公众号配置](config/rss_sources.wechat.json) 从 49 个关注账号中选取 25 个已核验的公开 RSS。每次校验文章所属账号、发布时间和原文链接。共享快照只在全批通过且有新增文章时更新。

### 扩展（可选）：私有微信公众号订阅自动合并（wechat-download-api / 任意本地 RSS 引擎）

纯微信生态内的精品公众号（无官方公开 RSS，且电脑版微信 4.x 不会把订阅号写入本地数据库）可通过零第三方中转的开源项目 [wechat-download-api](https://github.com/tmwgsicp/wechat-download-api)（直连微信公众平台）或任意本地 RSS 聚合服务转成标准全文 RSS 2.0 源并自动合并进 SignalBrief：

1. 将 [`config/rss_sources.local.example.json`](config/rss_sources.local.example.json) 复制为同目录的 `rss_sources.local.json`（已被 `.gitignore` 忽略，绝不会提交到公开仓库）；
2. `fetch_briefing.py` 每次运行都会**自动发现并合并**同目录的 `rss_sources.local.json`，开启 `"splitByAuthor": true` 后会自动按每个公众号名称拆分归属（支持 `[公众号名] 标题` 前缀与 Atom `<author>`，如 `公众号·Founder Park`、`公众号·数字生命卡兹克`），并在本地引擎未启动时静默降级不阻塞主流程。

#### 精选 49 个纯微信公众号纯名称清单（可复制一键批量导入）

完整纯文本名单见 [`config/wechat_accounts.txt`](config/wechat_accounts.txt)（每行一个，直接复制粘贴即可批量订阅；已由第一层公开源覆盖的 36氪、虎嗅、极客公园、晚点LatePost、第一财经、知识分子、NVIDIA 等不再重复列出）：

- **AI / 科技与硬核博主（19 个）**：机器之心、Founder Park、十字路口Crossing、数字生命卡兹克、赛博禅心、刘小排r、正面AI、葬AI、奇绩创坛、红杉汇、腾讯研究院、Datawhale、半导体行业观察、云头条、硅谷101、逛逛GitHub、缸中之脑cybernetics、电手、程苓峰
- **财经、商业与创投（11 个）**：财联社、21世纪经济报道、投中网、中国基金报、Z Finance、巫师财经、巨潮WAVE、棱镜、东不压桥研究院、龙头递进、多鲸
- **时政、深度媒体与思想观察（19 个）**：新华社、求是网、国家安全部、半月谈、政知见、环球时报、观察者网、南风窗、文化纵横、中国日报双语新闻、后沙月光、明叔杂谈、底线思维、情报分析师、KnowYourself、elsewhere别处发生、满分激光枪、潜云思绪、叫小宋 别叫总

> **信得过我的朋友可免配置**：不想自己装公众号引擎的，直接把邮箱发给我，每天上午 10:00 同步直推完整版（50 公开源 + 25 个免登录公众号）到你邮箱。

> **如何同步后续新增的优质源？**  
> 在仓库目录运行 `git pull`，再重新运行一次 `install.ps1` / `install.sh` 即可无痛更新（不会覆盖你的邮箱配置和本地 `rss_sources.local.json`）。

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
│   ├── rss_sources.json               # 50 个实测直连可靠深度信息源
│   ├── rss_sources.wechat.json        # 25 个免登录公众号
│   ├── rss_sources.local.example.json # 本地私有源 / 微信公众号合并模板
│   ├── wechat_accounts.txt            # 49 个精选纯微信公众号纯名称清单（可复制批量导入）
│   ├── qqmail_config.example.json     # QQ 邮箱配置模板
│   └── sidecar.example.json           # Antigravity 每天 10:00 定时任务模板
├── scripts/
│   ├── fetch_briefing.py              # 核心采集器（50 公开源 + 本地私有公众号 RSS 自动合并）
│   ├── export_for_chat.py           # 豆包 / Kimi / DeepSeek / ChatGPT 一键打包器
│   ├── generate_briefing_api.py     # 零依赖 API 简报生成器（Gemini / OpenAI 兼容）
│   ├── push_email.py                # Markdown → 响应式 HTML 邮件推送
│   ├── weflow_ensure.py             # 可选 Windows 本机微信扩展自愈模块
│   └── doctor.py                    # 一键体检工具
├── .github/workflows/
│   └── daily-briefing.yml           # GitHub Actions 云端 10:00 定时工作流
└── outputs/                         # 公开脱敏简报样本归档
```
