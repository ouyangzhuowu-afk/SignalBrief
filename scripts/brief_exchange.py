"""OneDrive handoff. Run with --help. Never sync the original raw file."""
import argparse
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

TZ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[1]


def write(path, data):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read(path):
    if path.stat().st_size > 32000000:
        raise ValueError("Oversized input")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def clean_url(url):
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc != "mp.weixin.qq.com":
        return ""
    if re.fullmatch(r"/s/[A-Za-z0-9_-]+", u.path):
        return "https://mp.weixin.qq.com" + u.path
    q = dict(parse_qsl(u.query))
    if u.path == "/s" and all(q.get(k) for k in ("__biz", "mid", "idx", "sn")):
        return "https://mp.weixin.qq.com/s?" + urlencode(
            {k: q[k] for k in ("__biz", "mid", "idx", "sn")})
    return ""


def select(data, now, seen):
    groups = {}
    for feed in data["rssFeeds"]:
        if feed.get("category") != "wechat_mp":
            continue
        name = feed["name"].strip()[:80]
        for item in feed["articles"]:
            link = clean_url(item.get("link", ""))
            if not link or link in seen:
                continue
            try:
                dt = datetime.fromisoformat(item["publishedAt"])
                if not timedelta(0) <= now - dt <= timedelta(hours=24):
                    continue
            except (KeyError, TypeError, ValueError):
                continue
            title = item.get("title", "").strip()[:240]
            if not title:
                continue
            seen.add(link)
            groups.setdefault(name, []).append(dict(
                title=title, link=link, publishedAt=dt.isoformat(),
                summary=(item.get("summary") or "")[:1200]))
    return [dict(name=n, category="wechat_mp", count=len(a), articles=a)
            for n, a in groups.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["collect", "export", "merge"])
    parser.add_argument("--raw", type=Path, help="export: author raw JSON; merge: local daily.json")
    parser.add_argument("--folder", type=Path, help="Existing private shared folder outside Git")
    args = parser.parse_args()
    folder = args.folder or Path(os.environ["OneDrive"]) / "SignalBrief-Exchange"
    folder = folder.resolve()
    if not folder.is_dir() or any((p / ".git").exists() for p in [folder, *folder.parents]):
        parser.error("Select an existing shared directory outside Git")
    file = folder / "wechat-latest.json"
    now = datetime.now(TZ)
    if args.mode == "collect":
        from fetch_briefing import _fetch_single_source
        data = {"rssFeeds": []}
        for cfg in read(ROOT / "config/rss_sources.local.json")["feeds"]:
            if cfg.get("category") == "wechat_mp":
                feeds, error = _fetch_single_source(cfg, now - timedelta(hours=24))
                if error:
                    raise RuntimeError("WeChat RSS unavailable")
                data["rssFeeds"].extend(feeds)
    else:
        if not args.raw:
            parser.error("--raw required")
        data = read(args.raw)
    if args.mode != "merge":
        feeds = select(data, now, set())
        if not feeds:
            raise SystemExit("No eligible articles. Previous snapshot unchanged.")
        write(file, dict(version=1, exportedAt=now.isoformat(), rssFeeds=feeds))
        print("Exported articles:", sum(f["count"] for f in feeds))
        return
    if not file.exists():
        print("No shared snapshot. Public sources only.")
        return
    package = read(file)
    age = now - datetime.fromisoformat(package["exportedAt"])
    if package["version"] != 1 or not timedelta(0) <= age <= timedelta(hours=24):
        print("Stale or unsupported snapshot. Public sources only.")
        return
    seen = {clean_url(a["link"]) for f in data["rssFeeds"] for a in f["articles"]}
    feeds = select(package, now, seen)
    count = sum(f["count"] for f in feeds)
    if feeds:
        data["rssFeeds"] = feeds + data["rssFeeds"]
        data["rssActiveFeeds"] += len(feeds)
        data["rssConfiguredFeeds"] += len(feeds)
        data["rssTotalArticles"] += count
        write(args.raw, data)
    print("Imported articles:", count, "snapshot:", package["exportedAt"])


if __name__ == "__main__":
    main()
