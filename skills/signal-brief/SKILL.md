---
name: signal-brief
description: 生成《SignalBrief 每日信号简报》。当用户要求生成今天的每日简报、科技/AI/财经/出海情报汇总、运行 SignalBrief、或采集 50 个全球可靠深度信息源并输出中文四栏深度简报时触发本技能。
---

# SignalBrief（信标简报）技能指南

本技能适用于 **Claude Code、OpenAI Codex、WorkBuddy、Antigravity、Cursor** 等所有支持本地脚本执行的 AI Agent。

## 定位脚本目录

按以下优先级定位 `scripts/fetch_briefing.py` 与 `config/rss_sources.json`：
1. 当前技能目录自身（与本 `SKILL.md` 同级的 `scripts/` 与 `config/`）；
2. 当前工作区根目录下的 `scripts/` 与 `config/`。

## 严格执行步骤

### 1. 采集过去 24 小时全球 50 个可靠信息源
在终端执行纯 Python 标准库脚本（无需 `pip install` 任何依赖，默认纯公开可靠信息源模式，约 7 秒完成）：

```bash
python <SKILL_OR_REPO_DIR>/scripts/fetch_briefing.py --hours 24 --rss-only --rss-config <SKILL_OR_REPO_DIR>/config/rss_sources.json --out <OUTPUT_DIR>/.latest_raw.json
```

> - Windows 终端执行前请设置 UTF-8：`$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); $env:PYTHONUTF8 = "1"`。
> - `<OUTPUT_DIR>` 默认使用 `~/Documents/SignalBrief`（或当前仓库的 `outputs/`）。
> - 仅当用户明确要求“同时读取我自己的本机微信”且本机已配置 WeFlow 时，才去掉 `--rss-only`。

### 2. 读取原始聚合数据
读取刚生成的 `.latest_raw.json`（包含 `rssFeeds` 50 源长摘要、活跃源数、文章数与临时错误列表）。

### 3. 去重、聚类与交叉印证
- 对全部文章按事件/主题做去重与合并；
- 多家可靠源同时报道的事件升级为「今日必看」核心信号；
- 过滤水文、软广与纯标题党；只使用原始数据中真实存在的事实、数字与链接，**严禁编造链接或数据**。

### 4. 用中文撰写固定四栏高密度简报
拒绝浅层标题流水账！每条重点事件必须写清 **「核心事实与一手关键数字/技术细节 + 背后逻辑/为什么值得关注」** 并注明印证来源：

```markdown
# SignalBrief 每日信号简报 · YYYY-MM-DD

> **采集窗口**：北京时间过去 24 小时  
> **来源覆盖**：XX / 50 个活跃公开深度信息源（共 XXX 篇原始资讯，去重聚类精编）

## 一、今日必看（Top 3–5 关键信号）
（跨源交叉印证的重大事件，每条 2–4 句话写透 + 印证来源）

## 二、AI / 科技、硬核工具与出海创业
（分小节覆盖：模型与算力、开发者工具与 AI 安全、出海创业/SaaS 增长与全球商业化）

## 三、宏观、政策与财经脉络
（提炼影响趋势的央行利率、汇率市场、监管政策、地缘与结构性变量）

## 四、深度长文精选
（挑出 3 篇最值得精读的长文，结合正文摘要写出核心论点，并附可点击原文链接）
```

### 5. 保存归档并可选推送邮件
1. 将完整 Markdown 保存为 `<OUTPUT_DIR>/YYYY-MM-DD.md`（使用当天北京时间日期）；
2. 若检测到 `qqmail_config.json` 已填入真实邮箱与授权码（或设置了 `QQMAIL_EMAIL` / `QQMAIL_AUTH_CODE` 环境变量），调用邮件推送脚本：
   ```bash
   python <SKILL_OR_REPO_DIR>/scripts/push_email.py --file "<OUTPUT_DIR>/YYYY-MM-DD.md" --title "SignalBrief 每日信号简报 · YYYY-MM-DD"
   ```
3. 在回复中直接呈现完整简报内容、本地保存路径与推送状态。
