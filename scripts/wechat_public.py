"""Collect the public WeChat list. Stage a candidate without changing Drive's mirror."""
import argparse
import hashlib
import json
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import brief_exchange as exchange
import fetch_briefing as fb

CONFIG = Path(fb.RSS_CONFIG_PATH).with_name("rss_sources.wechat.json")
FEED_URL = re.compile(r"https://wechat2rss\.(?:bestblogs\.dev|xlab\.app)/feed/[0-9a-f]+\.xml")
UNSAFE = re.compile(
    r"127\.0\.0\.1|localhost|(?:access_token|refresh_token|authkey|cookie|sessionid|wxuin|"
    r"pass_ticket|appmsg_token|wxtoken|slave_sid|slave_user|openid|auth_token|wx_key|"
    r"api_key|password|authorization|session_key)\s*[:=]|Bearer\s+[A-Za-z0-9._-]{12}", re.I)


def sources():
    configs = exchange.read(CONFIG)["feeds"]
    if len(configs) != 25 or any(len({c[k] for c in configs}) != 25
                                 for k in ("name", "url", "wechatBiz")):
        raise ValueError("Expected 25 distinct public accounts")
    for cfg in configs:
        if (set(cfg) != {"name", "category", "url", "wechatBiz", "maxItems"}
                or cfg["category"] != "wechat_mp" or not FEED_URL.fullmatch(cfg["url"])
                or not cfg["wechatBiz"]):
            raise ValueError("Invalid public feed configuration")
    return configs


def checked(feeds):
    if UNSAFE.search(json.dumps(feeds, ensure_ascii=False)):
        raise ValueError("Potential private content in export")
    return feeds


def collect_sources(configs, now, *, failures=None, hours=24):
    # Verify dated entries even on quiet days. An empty or broken channel cannot
    # prove successful collection. The exporter applies the actual 24-hour window.
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)

    def fetch(cfg):
        try:
            groups, error = fb._fetch_single_source(dict(cfg, optional=False), epoch)
            if error or len(groups) != 1 or not groups[0]["articles"]:
                return None
            group = groups[0]
            for item in group["articles"]:
                link = exchange.clean_url(item["link"])
                biz = parse_qs(urlsplit(link).query).get("__biz")
                if not link or ("wechatBiz" in cfg and biz != [cfg["wechatBiz"]]):
                    return None
            return group
        except (KeyError, TypeError, ValueError, OSError):
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        batch = list(pool.map(fetch, configs))
    failed = [c["name"] for c, result in zip(configs, batch) if not result]
    if failed and failures is None:
        raise RuntimeError("Unverified WeChat feeds: " + ", ".join(failed))
    if failures is not None:
        failures.extend(failed)
    groups = exchange.select({"rssFeeds": [f for f in batch if f]}, now, set())
    if hours < 24:
        for group in groups:
            items = [a for a in group["articles"]
                     if now - datetime.fromisoformat(a["publishedAt"]) <= timedelta(hours=hours)]
            group.update(articles=items, count=len(items))
        groups = [g for g in groups if g["count"]]
    return checked(groups)


def briefing(now, hours):
    """Keep verified feeds in a degraded brief. Drive export is always strict."""
    failures = []
    configs = sources()
    try:
        groups = collect_sources(configs, now, failures=failures, hours=hours)
    except ValueError:
        groups, failures = [], [c["name"] for c in configs]
    problems = [dict(source=name, error="公众号源未通过校验") for name in failures]
    return groups, problems, configs


def links(groups):
    return {a["link"] for f in groups for a in f["articles"]}


def refresh(path, now, feeds):
    previous = set()
    if path.exists():
        old = exchange.read(path)
        if set(old) != {"version", "exportedAt", "rssFeeds"} or old["version"] != 1:
            raise ValueError("Invalid previous snapshot")
        timestamp = datetime.fromisoformat(old["exportedAt"])
        if (timestamp > now or not old["rssFeeds"]
                or old["rssFeeds"] != exchange.select(old, timestamp, set())):
            raise ValueError("Invalid previous snapshot content or timestamp")
        previous = links(old["rssFeeds"])
    groups = checked(exchange.select({"rssFeeds": feeds}, now, set()))
    if not links(groups) - previous:
        return False
    exchange.write(path, dict(version=1, exportedAt=now.isoformat(), rssFeeds=groups))
    return True


def from_daily(data, configs, now):
    end = datetime.fromisoformat(data["fetchedAt"])
    expected = {c["name"]: c["wechatBiz"] for c in configs}
    if (data.get("windowHours") != 24 or not timedelta() <= now - end <= timedelta(hours=1)
            or set(data.get("wechatVerified", [])) != set(expected)):
        raise ValueError("Incomplete or stale WeChat collection")
    groups = [g for g in data["rssFeeds"] if g["category"] == "wechat_mp"]
    if exchange.select({"rssFeeds": groups}, end, set()) != groups:
        raise ValueError("Invalid WeChat articles")
    for group in groups:
        for item in group["articles"]:
            if parse_qs(urlsplit(item["link"]).query).get("__biz") != [expected[group["name"]]]:
                raise ValueError("Unexpected WeChat account")
    return checked(groups), end


def stage_candidate(path, directory):
    # Normalize only new candidates. Text transports may add a final LF.
    # Hash the exact bytes the Drive connector must upload.
    payload = path.read_bytes().rstrip(b"\r\n") + b"\n"
    path.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()
    candidate = directory / ("wechat-candidate-" + sha + ".json")
    path.replace(candidate)
    return candidate, sha, len(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--from-daily", type=Path, help="Use the same verified batch as the brief")
    args = parser.parse_args()
    os.umask(0o077)
    mirror = args.baseline.resolve(strict=True)
    if any((p / ".git").exists() for p in mirror.parents):
        parser.error("Use a mirror outside Git")
    original = mirror.read_bytes()
    if hashlib.sha256(original).hexdigest() != args.expected_sha256.lower():
        parser.error("Local mirror differs from Drive. Refresh the mirror first.")
    now = datetime.now(exchange.TZ)
    configs = sources()
    if args.from_daily:
        groups, now = from_daily(exchange.read(args.from_daily), configs, now)
    else:
        groups = collect_sources(configs, now)
    stats = dict(checked=len(configs), active=len(groups), articles=len(links(groups)),
                 asOf=now.isoformat())
    with tempfile.TemporaryDirectory(dir=mirror.parent) as stage:
        path = Path(stage) / "wechat-latest.json"
        path.write_bytes(original)
        if not refresh(path, now, groups):
            print(json.dumps(dict(status="UNCHANGED", **stats)))
            return
        candidate, sha, size = stage_candidate(path, mirror.parent)
        print(json.dumps(dict(status="UPDATED", path=str(candidate), sha256=sha, size=size,
                              new=len(links(groups) - links(json.loads(original)["rssFeeds"])),
                              **stats), ensure_ascii=False))


if __name__ == "__main__":
    main()
