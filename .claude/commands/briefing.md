---
description: 生成今天的《SignalBrief 每日信号简报》（采集 44 个全球可靠信息源并输出四栏深度简报）
---

请按照 `skills/signal-brief/SKILL.md` 的标准流程，生成今天的《SignalBrief 每日信号简报》：

1. 运行 `python scripts/fetch_briefing.py --hours 24 --rss-only --rss-config config/rss_sources.json --out outputs/.latest_raw.json` 采集过去 24 小时 44 个公开可靠深度信息源。
2. 读取 `outputs/.latest_raw.json`，做去重、主题聚类与跨源交叉印证。
3. 用中文按固定四栏结构（今日必看 Top 3–5、AI/科技与出海创业、宏观与财经脉络、深度长文精选 Top 3）撰写高信息密度简报，保留一手数据与原文链接。
4. 保存到 `outputs/YYYY-MM-DD.md`（北京时间当天日期）；如用户已配置 QQ 邮箱则顺手调用 `scripts/push_email.py` 推送，并在对话中直接展示完整简报。
