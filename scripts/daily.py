"""Collect both editions, report source coverage and write link digests."""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import urlopen

import fetch_briefing as fb
import think_research
import wechat_public


class FeedLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("type") in ("application/rss+xml", "application/atom+xml"):
            if attrs.get("href"):
                self.urls.append(attrs["href"])


def official_feed(domain):
    with urlopen(f"https://{domain}/", timeout=12) as response:
        parser = FeedLinks()
        parser.feed(response.read(500_000).decode("utf-8", "replace"))
        for href in parser.urls:
            url = urljoin(response.url, href)
            host = urlsplit(url).hostname or ""
            if url.startswith("https://") and (host == domain or host.endswith("." + domain)):
                return url
    raise ValueError("未发现官网 RSS")


def collect(source, cutoff):
    cfg = source.copy()
    domain = cfg.get("domain")
    try:
        if domain == "wilsoncenter.org":
            articles = think_research.wilson_leads(cutoff)
            if not articles:
                return [], "官网目录窗口内无条目", None
            return [dict(name=cfg["name"], category=cfg["category"], count=len(articles),
                         articles=articles)], "官网目录", None
        if domain:
            cfg["url"] = cfg.get("feed") or official_feed(domain)
        feeds, error = fb._fetch_single_source(cfg, cutoff)
        if not error:
            return feeds, "直连" if feeds else "窗口内无条目", None
        reason = error["error"]
    except Exception as exc:
        reason = str(exc)

    # Only use an index for known publisher domains, never a shared feed host.
    fallback = {
        "Bloomberg Markets": "bloomberg.com/markets",
        "CNBC Markets": "cnbc.com/markets",
        "The Economist Finance": "economist.com/finance-and-economics",
        "量子位": "qbitai.com",
        "极客公园": "geekpark.net",
        "知识分子": "zhishifenzi.com",
        "a16z": "a16z.com",
        "Import AI": "importai.substack.com",
    }
    site = domain or fallback.get(cfg["name"])
    if site:
        locale = "hl=zh-CN&gl=CN&ceid=CN:zh-Hans" if site.endswith((".cn", "zhishifenzi.com", "qbitai.com", "geekpark.net")) else "hl=en-US&gl=US&ceid=US:en"
        query = urlencode({"q": "site:" + site})
        cfg["url"] = f"https://news.google.com/rss/search?{query}&{locale}"
        # A dated older item verifies the index even on quiet days.
        feeds, error = fb._fetch_single_source(cfg, cutoff - timedelta(days=365))
        if feeds:
            articles = [a for a in feeds[0]["articles"] if a["publishedAtUnixMs"] >= cutoff.timestamp() * 1000]
            if not articles:
                return [], "索引窗口内无条目", None
            feeds[0]["articles"] = articles
            feeds[0]["count"] = len(articles)
            for feed in feeds:
                feed["name"] += "（Google News 索引）"
                for article in feed["articles"]:
                    article["summary"] = ""
            return feeds, "索引补充", None
        reason += " / " + (error["error"] if error else "索引无近期结果")
    return [], "未核实", {"source": cfg["name"], "error": reason}


def run(edition, sources, hours, date, output):
    if edition == "think":
        hours = think_research.WEEK_HOURS
    now = datetime.now(timezone(timedelta(hours=8)))
    cutoff = now - timedelta(hours=hours)
    feeds, errors, coverage = [], [], []
    configured = len(sources)
    if edition == "daily":
        feeds, errors, channels = wechat_public.briefing(now, hours)
        configured += len(channels)
        counts = {f["name"]: f["count"] for f in feeds}
        failed = {e["source"] for e in errors}
        for channel in channels:
            name = channel["name"]
            status = "未核实" if name in failed else ("直连" if name in counts else "窗口内无条目")
            coverage.append(f'- {name} · {status} · {counts.get(name, 0)} 篇')
        print(f'WeChat RSS verified {len(channels)-len(failed)}/{len(channels)}, '
              f'active {len(feeds)}, articles {sum(counts.values())}')
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = pool.map(lambda cfg: collect(cfg, cutoff), sources)
        for cfg, (items, status, error) in zip(sources, results):
            items = fb.through(items, now)
            if not items and not error:
                status = "窗口内无条目"
            feeds.extend(items)
            if error:
                errors.append(error)
                print(cfg["name"], error["error"])
            coverage.append(f'- {cfg["name"]} · {status} · {sum(f["count"] for f in items)} 篇')
    total = sum(f["count"] for f in feeds)
    raw = dict(fetchedAt=now.isoformat(), windowHours=hours, rssConfiguredFeeds=configured,
               rssActiveFeeds=len(feeds), rssTotalArticles=total, rssFeeds=feeds, rssErrors=errors)
    if edition == "daily":
        raw["wechatVerified"] = [c["name"] for c in channels if c["name"] not in failed]
    else:
        think_research.enrich(raw, sources)
        print(f"THINK_WINDOW {now.isoformat()} {hours:g}")
        detail = think_research.summary(raw)
        print("::notice::" + detail)
        absent = [s["name"] for s in raw["deepResearch"]["coverage"]
                  if not (s["bodies"] or s["archive"] or s["repository"])]
        if absent:
            print("::warning::所有渠道均未取得正文 " + "、".join(absent))
        if os.getenv("SIGNALBRIEF_SOURCE_AUDIT") == "1":
            think_research.audit(raw["deepResearch"])
    (output / f"{edition}.json").write_text(json.dumps(raw, ensure_ascii=False))
    title = "全球智库观察" if edition == "think" else "每日信号简报"
    stats = f"过去 {hours:g} 小时，{configured} 个来源，{len(feeds)} 个有更新，{total} 篇，{len(errors)} 个未核实"
    if edition == "think":
        stats = "订阅与索引线索（不代表已取得正文） · " + stats
    missing = "、".join(error["source"] for error in errors)
    fallback = "、".join(feed["name"] for feed in feeds if "Google News" in feed["name"])
    level = "warning" if errors or not total else "notice"
    print(f"::{level}::{title} {stats}。未核实：{missing or '无'}。索引补充：{fallback or '无'}")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as report:
            print(f"## {title}\n\n{stats}\n", *coverage, sep="\n", file=report)
            if edition == "think":
                print("\n### 官网正文与发布时间\n", detail, "\n", file=report)
                for row in raw["deepResearch"]["coverage"]:
                    print(f"- {row['name']} · 近七天 {row['week']}（仅日期 {row['weekDate']}，"
                          f"PDF {row['weekPDF']}，其中研究类 PDF {row['weekResearchPDF']}，"
                          f"另按体裁统计书评 {row['weekReview']}） · 背景 {row['bodies']-row['week']}"
                          f" · 往期或月度 {row['archive']} · 出版存档 {row['repository']}"
                          f" · PDF {row['pdf']} · 官方项目或期刊 {row['project']}", file=report)
    if edition == "think":
        return sum(s["bodies"] > 0 for s in raw["deepResearch"]["coverage"]) >= 2 and not errors
    if total:
        lines = [f"# SignalBrief {title} · {date}", "", "> " + stats, ""]
        for feed in feeds:
            lines.append(f'## {feed["category"]} · {feed["name"]}')
            for article in feed["articles"][:3]:
                link = article["link"]
                if link.startswith(("https://", "http://")):
                    lines.append(f'- [{article["title"]}]({link})')
                else:
                    lines.append("- " + article["title"])
            lines.append("")
        lines.extend(["## 信源覆盖", "", *coverage])
        (output / f"{edition}.md").write_text("\n".join(lines) + "\n")
    return bool(total) and not errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=float, default=24)
    parser.add_argument("--date", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 0 < args.hours <= 8760:
        parser.error("hours must be in (0, 8760]")
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    daily = json.loads(Path("config/rss_sources.json").read_text())["feeds"]
    think = json.loads(Path("config/think_tanks.json").read_text())
    healthy = True
    for edition, sources, minimum in (("daily", daily, 50), ("think", think, 27)):
        if len({s.get("domain") or s.get("url") for s in sources}) < minimum:
            raise ValueError(f"{edition}: fewer than {minimum} unique sources")
        if not run(edition, sources, args.hours, args.date, args.output):
            healthy = False
    if not healthy:
        (args.output / "incomplete").touch()
        print("::warning::Source coverage incomplete. See job summary.")
