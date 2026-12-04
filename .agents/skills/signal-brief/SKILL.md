---
name: signal-brief
description: 生成《SignalBrief 每日信号简报》。当用户要求生成今天的每日简报、科技/AI/财经/出海情报汇总、运行 SignalBrief、或采集 44 个全球可靠深度信息源并输出中文四栏深度简报时触发本技能。
---

# SignalBrief（信标简报）技能指南

完整指令见本仓库 `skills/signal-brief/SKILL.md`。快速执行流程：

1. 运行 `python scripts/fetch_briefing.py --hours 24 --rss-only --rss-config config/rss_sources.json --out outputs/.latest_raw.json`（Windows 下先设置 `PYTHONUTF8=1`）。
2. 读取 `outputs/.latest_raw.json`，对 44 个可靠信息源过去 24 小时的内容去重、聚类与交叉印证。
3. 严格按四栏高信息密度中文结构撰写简报（一、今日必看 Top 3–5；二、AI/科技、硬核工具与出海创业；三、宏观、政策与财经脉络；四、深度长文精选 Top 3 附原文链接），拒绝浅层流水账，不编造链接与数字。
4. 保存到 `outputs/YYYY-MM-DD.md`（当天北京时间日期）；如已配置 `qqmail_config.json` 或 `QQMAIL_*` 环境变量，运行 `python scripts/push_email.py --file outputs/YYYY-MM-DD.md` 发送邮件，并在回复中呈现简报。
