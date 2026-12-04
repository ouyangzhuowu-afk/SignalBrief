"""将过去 24 小时 44 个可靠信息源打包成单文件，供豆包 / Kimi / DeepSeek / ChatGPT 直接上传生成简报。"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import fetch_briefing as fb

_TZ_CN = timezone(timedelta(hours=8))

PROMPT_HEADER = """请根据下面整理的过去 24 小时全球可靠深度信息源原始资料，用中文撰写一份高信息密度、深且全的《SignalBrief 每日信号简报 · {date}》。

撰写要求：
1. 拒绝浅层标题流水账！每条重点事件必须写清「核心事实与一手关键数据/具体细节 + 为什么值得关注/后续影响」，并在末尾注明印证来源。
2. 对多家可靠源同时报道的事件做去重、聚类与跨源交叉印证，升级为「今日必看」；过滤广告与水文。
3. 严格只使用下面资料中真实存在的事实、数字与链接，不要编造任何链接或数据。
4. 按固定四栏 Markdown 结构输出：
   - **一、今日必看（Top 3–5 关键信号）**：跨源交叉印证的重磅事件，每条 2–4 句话写透并标明印证来源。
   - **二、AI / 科技、硬核工具与出海创业**：分小节梳理模型与算力、开发者工具/安全、出海创业与商业化打法。
   - **三、宏观、政策与财经脉络**：提炼央行利率、汇率、资本市场、监管政策与地缘动向。
   - **四、深度长文精选**：挑出 3 篇最值得精读的长文，结合正文摘要写出核心论点，并附原文链接。

==================================================
以下为采集到的原始资讯（共 {active}/{configured} 个活跃源，{total_articles} 篇）
==================================================
"""


def _build_chat_packet(raw: dict, date_str: str, max_summary_chars: int = 420) -> str:
    header = PROMPT_HEADER.format(
        date=date_str,
        active=raw.get("rssActiveFeeds", 0),
        configured=raw.get("rssConfiguredFeeds", 0),
        total_articles=raw.get("rssTotalArticles", 0),
    )
    parts = [header]
    for feed in raw.get("rssFeeds") or []:
        parts.append(f"\n### 来源：{feed.get('name')} [{feed.get('category')}]")
        for a in feed.get("articles") or []:
            title = (a.get("title") or "").strip()
            link = (a.get("link") or "").strip()
            pub = (a.get("publishedAt") or "")[:16].replace("T", " ")
            summary = (a.get("summary") or "").strip()
            if len(summary) > max_summary_chars:
                summary = summary[:max_summary_chars].rstrip() + "..."
            parts.append(f"- 【{title}】({pub})\n  链接: {link}\n  摘要: {summary}")
    return "\n".join(parts) + "\n"


def _try_copy_clipboard(text: str) -> bool:
    try:
        if sys.platform == "win32":
            p = subprocess.Popen(["clip"], stdin=subprocess.PIPE)
            p.communicate(text.encode("utf-16le"))
            return p.returncode == 0
        if sys.platform == "darwin":
            p = subprocess.Popen(["pbcopy"], stdin=subprocess.PIPE)
            p.communicate(text.encode("utf-8"))
            return p.returncode == 0
    except Exception:
        return False
    return False


def main() -> int:
    today = datetime.now(_TZ_CN).strftime("%Y-%m-%d")
    repo_root = os.path.dirname(SCRIPT_DIR)
    default_out = os.path.join(repo_root, "outputs", f"today_for_chat_{today}.txt")

    parser = argparse.ArgumentParser(
        description="Fetch 44 RSS sources and export a single ready-to-upload prompt packet for Doubao / Kimi / ChatGPT / DeepSeek."
    )
    parser.add_argument("--hours", type=float, default=24.0, help="Lookback window in hours (default: 24)")
    parser.add_argument("--rss-config", default=fb.RSS_CONFIG_PATH, help="Path to rss_sources.json")
    parser.add_argument("--out", default=default_out, help="Output .txt file path")
    parser.add_argument("--copy", action="store_true", help="Also copy content to clipboard if supported")
    args = parser.parse_args()

    rss_results, rss_errors, rss_configured = fb.fetch_rss_feeds(args.hours, config_path=args.rss_config)
    total_articles = sum(x["count"] for x in rss_results)
    raw = {
        "fetchedAt": datetime.now(_TZ_CN).isoformat(),
        "windowHours": args.hours,
        "rssConfiguredFeeds": rss_configured,
        "rssActiveFeeds": len(rss_results),
        "rssTotalArticles": total_articles,
        "rssErrors": rss_errors,
        "rssFeeds": rss_results,
    }

    packet = _build_chat_packet(raw, today)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(packet)

    copied = _try_copy_clipboard(packet) if args.copy else False
    size_kb = os.path.getsize(args.out) / 1024.0
    print(
        f"OK: 已打包 {len(rss_results)}/{rss_configured} 个活跃源共 {total_articles} 篇资讯 "
        f"({size_kb:.1f} KB, 失败 {len(rss_errors)} 个) -> {args.out}"
    )
    if copied:
        print("OK: 已同步复制到剪贴板，可直接粘贴发送。")
    print("下一步：打开 豆包 / Kimi / DeepSeek / ChatGPT，把该 .txt 文件直接拖进对话框发送即可生成今日深度简报！")
    return 0


if __name__ == "__main__":
    sys.exit(main())
