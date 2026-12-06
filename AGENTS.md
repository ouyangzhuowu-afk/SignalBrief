# SignalBrief Agent Instructions

This repository contains **SignalBrief（信标简报）**, a zero-dependency daily intelligence briefing system covering 50 curated global tech/AI, macro/finance, startup, and longform RSS sources.

## When the user asks to generate today's briefing
Follow `skills/signal-brief/SKILL.md` strictly:
1. Run `python scripts/fetch_briefing.py --hours 24 --rss-only --rss-config config/rss_sources.json --out outputs/.latest_raw.json` (on Windows PowerShell, set `PYTHONUTF8=1` and UTF-8 console output first).
2. Read `outputs/.latest_raw.json`.
3. Deduplicate, cluster by event/topic, cross-verify across sources, and write a high-density Chinese four-section briefing (`# SignalBrief 每日信号简报 · YYYY-MM-DD`).
4. Save to `outputs/YYYY-MM-DD.md` (Beijing time) and optionally run `scripts/push_email.py` if QQ Mail credentials are configured.

## Safety & privacy rules
- Never commit `qqmail_config.json`, `.latest_raw.json`, `.env`, or any API keys / tokens.
- Never fabricate URLs or statistics not present in the fetched raw JSON.
