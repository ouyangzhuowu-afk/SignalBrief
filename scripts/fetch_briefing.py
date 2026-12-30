import argparse
import concurrent.futures
import email.utils
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MCP_CONFIG_PATH = os.environ.get(
    "MCP_CONFIG_PATH",
    os.path.expanduser(r"~\.gemini\config\mcp_config.json"),
)
_DEFAULT_RSS_CANDIDATES = [
    os.path.join(SCRIPT_DIR, "rss_sources.json"),
    os.path.join(os.path.dirname(SCRIPT_DIR), "config", "rss_sources.json"),
]
RSS_CONFIG_PATH = next(
    (p for p in _DEFAULT_RSS_CANDIDATES if os.path.exists(p)),
    _DEFAULT_RSS_CANDIDATES[0],
)
BASE_URL = os.environ.get("WEFLOW_BASE_URL", "http://127.0.0.1:17870")
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_TZ_CN = timezone(timedelta(hours=8))

sys.path.insert(0, SCRIPT_DIR)
try:
    from weflow_ensure import (
        ensure_weflow_ready,
        is_wechat_running,
        is_weflow_foreground,
        terminate_weflow_processes,
    )
except Exception:
    ensure_weflow_ready = None
    is_wechat_running = None
    is_weflow_foreground = None
    terminate_weflow_processes = None


def load_tokens() -> list[tuple[str, str]]:
    with open(MCP_CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    tokens: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name, entry in cfg.get("mcpServers", {}).items():
        if not isinstance(entry, dict):
            continue
        url = entry.get("serverUrl") or entry.get("url") or ""
        if "127.0.0.1:17870" not in url and "localhost:17870" not in url:
            continue
        auth = (entry.get("headers") or {}).get("Authorization", "")
        if auth.startswith("Bearer "):
            tok = auth[len("Bearer "):].strip()
            if tok and tok not in seen:
                seen.add(tok)
                tokens.append((name, tok))
    if not tokens:
        raise RuntimeError("No WeFlow Bearer tokens found in mcp_config.json")
    return tokens


def query_weflow(token: str, operation: str, inp: dict, timeout: int = 18) -> dict:
    payload = json.dumps({"operation": operation, "input": inp}).encode("utf-8")
    last_exc: Exception | None = None
    for attempt in range(2):
        req = urllib.request.Request(
            f"{BASE_URL}/v1/query",
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with _DIRECT_OPENER.open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_exc = exc
            if attempt == 0 and ("503" in str(exc) or "timed out" in str(exc).lower()):
                time.sleep(2.0)
                continue
            raise
    assert last_exc is not None
    raise last_exc


def fetch_all_conversations(token: str, delay_s: float, max_pages: int = 50) -> list[dict]:
    items = []
    seen = set()
    cursor = None
    for _ in range(max_pages):
        inp = {"limit": 200}
        if cursor:
            inp["cursor"] = cursor
        res = query_weflow(token, "conversations.list", inp)
        data = res.get("data", {})
        for item in data.get("items", []):
            cid = item.get("id")
            if cid and cid not in seen:
                seen.add(cid)
                items.append(item)
        next_cursor = data.get("nextCursor") or ""
        if not next_cursor:
            break
        cursor = next_cursor
        time.sleep(delay_s)
    return items


def fetch_recent_messages(token: str, conv_id: str, start_ms: int, delay_s: float, max_pages: int = 10) -> list[dict]:
    items = []
    cursor = None
    for _ in range(max_pages):
        inp = {"conversationId": conv_id, "startTimeUnixMs": start_ms, "limit": 100}
        if cursor:
            inp["cursor"] = cursor
        res = query_weflow(token, "messages.list", inp)
        data = res.get("data", {})
        batch = data.get("items", [])
        items.extend(batch)
        next_cursor = data.get("nextCursor") or ""
        if not next_cursor or not batch:
            break
        cursor = next_cursor
        time.sleep(delay_s)
    return items


def _strip_html(raw: str, max_len: int = 900) -> str:
    if not raw:
        return ""
    txt = html.unescape(raw)
    txt = re.sub(r"<script[\s\S]*?</script>", " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"<style[\s\S]*?</style>", " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) > max_len:
        txt = txt[:max_len].rstrip() + "..."
    return txt


def _best_summary(el: ET.Element, max_len: int) -> str:
    tags = [
        "{http://purl.org/rss/1.0/modules/content/}encoded",
        "{http://www.w3.org/2005/Atom}content",
        "description",
        "{http://www.w3.org/2005/Atom}summary",
    ]
    candidates: list[str] = []
    for tag in tags:
        child = el.find(tag)
        if child is not None and (child.text or "").strip():
            cleaned = _strip_html(child.text, max_len=max_len)
            if cleaned:
                candidates.append(cleaned)
    if not candidates:
        return ""
    return max(candidates, key=len)


def _parse_feed_dt(s: str) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _first_text(el: ET.Element, tags: list[str]) -> str:
    for tag in tags:
        child = el.find(tag)
        if child is not None and (child.text or "").strip():
            return child.text.strip()
    return ""


def _extract_link(el: ET.Element) -> str:
    link_el = el.find("link")
    if link_el is not None and (link_el.text or "").strip():
        return link_el.text.strip()
    for al in el.findall("{http://www.w3.org/2005/Atom}link"):
        rel = (al.attrib.get("rel") or "alternate").lower()
        href = (al.attrib.get("href") or "").strip()
        if href and rel == "alternate":
            return href
    for al in el.findall("{http://www.w3.org/2005/Atom}link"):
        href = (al.attrib.get("href") or "").strip()
        if href:
            return href
    return ""


def _extract_author(el: ET.Element) -> str:
    author_el = el.find("{http://www.w3.org/2005/Atom}author")
    if author_el is not None:
        name_el = author_el.find("{http://www.w3.org/2005/Atom}name")
        if name_el is not None and (name_el.text or "").strip():
            return _strip_html(name_el.text, max_len=60)
    raw = _first_text(
        el,
        [
            "{http://purl.org/dc/elements/1.1/}creator",
            "author",
            "{http://www.w3.org/2005/Atom}author",
        ],
    )
    return _strip_html(raw, max_len=60) if raw else ""


def _fetch_api_36kr(feed_cfg: dict, cutoff_utc: datetime) -> tuple[list[dict], dict | None]:
    name = feed_cfg.get("name", "36氪")
    cat = feed_cfg.get("category", "ai_tech")
    url = feed_cfg.get("url", "https://gateway.36kr.com/api/mis/nav/ifm/subNav/flow")
    max_items = int(feed_cfg.get("maxItems", 12))
    try:
        body = json.dumps(
            {
                "partner_id": "web",
                "timestamp": int(time.time() * 1000),
                "param": {
                    "subnavType": 1,
                    "subnavNick": "web_news",
                    "pageSize": max(max_items + 5, 18),
                    "pageEvent": 0,
                    "siteId": 1,
                    "platformId": 2,
                },
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
        items = data.get("data", {}).get("itemList", [])
        articles = []
        seen: set[str] = set()
        for it in items:
            tm = it.get("templateMaterial") or {}
            pub_ms = tm.get("publishTime")
            if not pub_ms:
                continue
            dt = datetime.fromtimestamp(int(pub_ms) / 1000.0, tz=timezone.utc)
            if dt < cutoff_utc:
                continue
            title = _strip_html(tm.get("widgetTitle") or "", max_len=180)
            if not title:
                continue
            iid = tm.get("itemId") or it.get("itemId")
            link = f"https://36kr.com/p/{iid}" if iid else ""
            dedup = link or title
            if dedup in seen:
                continue
            seen.add(dedup)
            summary = _strip_html(tm.get("summary") or "", max_len=900)
            author = _strip_html(tm.get("authorName") or "", max_len=60)
            art = {
                "title": title,
                "link": link,
                "publishedAt": dt.astimezone(_TZ_CN).isoformat(),
                "publishedAtUnixMs": int(dt.timestamp() * 1000),
                "summary": summary,
            }
            if author:
                art["author"] = author
            articles.append(art)
        articles.sort(key=lambda x: x["publishedAtUnixMs"], reverse=True)
        articles = articles[:max_items]
        if not articles:
            return [], None
        return [{"name": name, "category": cat, "url": url, "count": len(articles), "articles": articles}], None
    except Exception as exc:
        return [], {"source": f"api:{name}", "url": url, "error": str(exc)}


def _fetch_api_yicai(feed_cfg: dict, cutoff_utc: datetime) -> tuple[list[dict], dict | None]:
    name = feed_cfg.get("name", "第一财经")
    cat = feed_cfg.get("category", "macro_finance")
    url = feed_cfg.get("url", "https://www.yicai.com/api/ajax/getlatest?page=1&pagesize=15&type=news")
    max_items = int(feed_cfg.get("maxItems", 12))
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            items = json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
        if not isinstance(items, list):
            raise ValueError("Unexpected API response")
        articles = []
        seen: set[str] = set()
        for it in items:
            raw_dt = (it.get("CreateDate") or it.get("LastDate") or "").strip()
            if not raw_dt:
                continue
            try:
                dt_cn = datetime.fromisoformat(raw_dt)
                if dt_cn.tzinfo is None:
                    dt_cn = dt_cn.replace(tzinfo=_TZ_CN)
                dt = dt_cn.astimezone(timezone.utc)
            except Exception:
                continue
            if dt < cutoff_utc:
                continue
            title = _strip_html(it.get("NewsTitle") or "", max_len=180)
            if not title:
                continue
            rel = (it.get("url") or "").strip()
            link = f"https://www.yicai.com{rel}" if rel.startswith("/") else rel
            dedup = link or title
            if dedup in seen:
                continue
            seen.add(dedup)
            summary = _strip_html(it.get("NewsNotes") or "", max_len=900)
            articles.append(
                {
                    "title": title,
                    "link": link,
                    "publishedAt": dt.astimezone(_TZ_CN).isoformat(),
                    "publishedAtUnixMs": int(dt.timestamp() * 1000),
                    "summary": summary,
                }
            )
        articles.sort(key=lambda x: x["publishedAtUnixMs"], reverse=True)
        articles = articles[:max_items]
        if not articles:
            return [], None
        return [{"name": name, "category": cat, "url": url, "count": len(articles), "articles": articles}], None
    except Exception as exc:
        return [], {"source": f"api:{name}", "url": url, "error": str(exc)}


def _fetch_api_wscn(feed_cfg: dict, cutoff_utc: datetime) -> tuple[list[dict], dict | None]:
    name = feed_cfg.get("name", "华尔街见闻")
    cat = feed_cfg.get("category", "macro_finance")
    url = feed_cfg.get(
        "url",
        "https://api-one-wscn.awtmt.com/apiv1/content/information-flow?channel=global&accept=article&limit=15",
    )
    max_items = int(feed_cfg.get("maxItems", 12))
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
        items = data.get("data", {}).get("items", [])
        articles = []
        seen: set[str] = set()
        for row in items:
            res = row.get("resource") if isinstance(row, dict) else None
            if not isinstance(res, dict):
                continue
            ts = res.get("display_time")
            if not ts:
                continue
            dt = datetime.fromtimestamp(int(ts), tz=timezone.utc)
            if dt < cutoff_utc:
                continue
            title = _strip_html(res.get("title") or "", max_len=180)
            if not title:
                continue
            link = (res.get("uri") or "").strip()
            dedup = link or title
            if dedup in seen:
                continue
            seen.add(dedup)
            summary = _strip_html(res.get("content_short") or "", max_len=900)
            articles.append(
                {
                    "title": title,
                    "link": link,
                    "publishedAt": dt.astimezone(_TZ_CN).isoformat(),
                    "publishedAtUnixMs": int(dt.timestamp() * 1000),
                    "summary": summary,
                }
            )
        articles.sort(key=lambda x: x["publishedAtUnixMs"], reverse=True)
        articles = articles[:max_items]
        if not articles:
            return [], None
        return [{"name": name, "category": cat, "url": url, "count": len(articles), "articles": articles}], None
    except Exception as exc:
        return [], {"source": f"api:{name}", "url": url, "error": str(exc)}


def _fetch_api_latepost(feed_cfg: dict, cutoff_utc: datetime) -> tuple[list[dict], dict | None]:
    name = feed_cfg.get("name", "晚点LatePost")
    cat = feed_cfg.get("category", "longform")
    url = feed_cfg.get("url", "https://www.latepost.com/site/index")
    max_items = int(feed_cfg.get("maxItems", 8))
    try:
        form = urllib.parse.urlencode({"page": 1, "limit": max(max_items, 8)}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=form,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "X-Requested-With": "XMLHttpRequest",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
        rows = data.get("data", [])[:8]
        articles = []
        cutoff_date_cn = cutoff_utc.astimezone(_TZ_CN).date()
        for row in rows:
            title = _strip_html(row.get("title") or "", max_len=180)
            rel = (row.get("detail_url") or "").strip()
            if not title or not rel:
                continue
            link = f"https://www.latepost.com{rel}" if rel.startswith("/") else rel
            # LatePost list API returns a stale display string in release_time; verify exact date & excerpt from detail page.
            dt_utc: datetime | None = None
            excerpt = _strip_html(row.get("abstract") or row.get("intro") or "", max_len=1200)
            try:
                dreq = urllib.request.Request(
                    link,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
                )
                with urllib.request.urlopen(dreq, timeout=10) as dresp:
                    page = dresp.read(1_000_000).decode("utf-8", "replace")
                dm = re.search(r"(202\d)[/-](\d{1,2})[/-](\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", page)
                if dm:
                    y, mo, da = int(dm.group(1)), int(dm.group(2)), int(dm.group(3))
                    hh = int(dm.group(4)) if dm.group(4) else 12
                    mm = int(dm.group(5)) if dm.group(5) else 0
                    dt_cn = datetime(y, mo, da, hh, mm, tzinfo=_TZ_CN)
                    if dt_cn.date() < cutoff_date_cn:
                        continue
                    dt_utc = dt_cn.astimezone(timezone.utc)
                    if dt_utc < cutoff_utc and dt_cn.date() == cutoff_date_cn and not dm.group(4):
                        # Date-only stamp matching cutoff date: treat as within lookback window
                        dt_utc = cutoff_utc
                paras = re.findall(r"<p[^>]*>([\s\S]*?)</p>", page, flags=re.IGNORECASE)
                body = _strip_html(" ".join(paras[:15]), max_len=1200)
                if len(body) > len(excerpt):
                    excerpt = body
            except Exception:
                continue
            if dt_utc is None or dt_utc < cutoff_utc:
                continue
            articles.append(
                {
                    "title": title,
                    "link": link,
                    "publishedAt": dt_utc.astimezone(_TZ_CN).isoformat(),
                    "publishedAtUnixMs": int(dt_utc.timestamp() * 1000),
                    "summary": excerpt,
                }
            )
        articles.sort(key=lambda x: x["publishedAtUnixMs"], reverse=True)
        articles = articles[:max_items]
        if not articles:
            return [], None
        return [{"name": name, "category": cat, "url": url, "count": len(articles), "articles": articles}], None
    except Exception as exc:
        return [], {"source": f"api:{name}", "url": url, "error": str(exc)}


def _fetch_single_source(feed_cfg: dict, cutoff_utc: datetime) -> tuple[list[dict], dict | None]:
    ftype = (feed_cfg.get("type") or "rss").lower()
    if ftype == "api_36kr":
        return _fetch_api_36kr(feed_cfg, cutoff_utc)
    if ftype == "api_yicai":
        return _fetch_api_yicai(feed_cfg, cutoff_utc)
    if ftype == "api_wscn":
        return _fetch_api_wscn(feed_cfg, cutoff_utc)
    if ftype == "api_latepost":
        return _fetch_api_latepost(feed_cfg, cutoff_utc)

    name = feed_cfg.get("name", "unknown")
    cat = feed_cfg.get("category", "general")
    url = feed_cfg.get("url", "")
    max_items = int(feed_cfg.get("maxItems", 10))
    split_by_author = bool(feed_cfg.get("splitByAuthor", False))
    optional = bool(feed_cfg.get("optional", False))
    extra_headers = feed_cfg.get("headers") if isinstance(feed_cfg.get("headers"), dict) else {}
    summary_limit = 1200 if cat in ("longform", "wechat_mp") else 900
    is_local = "127.0.0.1" in url or "localhost" in url
    opener = _DIRECT_OPENER if is_local else urllib.request.build_opener()
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 DailyBriefing/1.2",
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            }
            headers.update({str(k): str(v) for k, v in extra_headers.items()})
            req = urllib.request.Request(url, headers=headers)
            with opener.open(req, timeout=18) as resp:
                raw = resp.read(12_000_000)
            txt = raw.decode("utf-8", "replace")
            txt = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", txt)
            try:
                root = ET.fromstring(txt.encode("utf-8"))
            except ET.ParseError:
                fixed = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", txt)
                root = ET.fromstring(fixed.encode("utf-8"))
            entries = root.findall(".//item")
            if not entries:
                entries = root.findall(".//{http://www.w3.org/2005/Atom}entry")

            if not entries and root.tag not in ("rss", "{http://www.w3.org/2005/Atom}feed"):
                raise ValueError("Unrecognized feed format")
            articles = []
            seen_keys: set[str] = set()
            for entry in entries:
                dt_str = _first_text(
                    entry,
                    [
                        "pubDate",
                        "{http://www.w3.org/2005/Atom}published",
                        "{http://www.w3.org/2005/Atom}updated",
                        "{http://purl.org/dc/elements/1.1/}date",
                    ],
                )
                dt = _parse_feed_dt(dt_str)
                if dt is None or dt < cutoff_utc:
                    continue
                title = _strip_html(
                    _first_text(entry, ["title", "{http://www.w3.org/2005/Atom}title"]),
                    max_len=180,
                )
                link = _extract_link(entry)
                summary = _best_summary(entry, max_len=summary_limit)
                author = _extract_author(entry)
                if not title:
                    continue
                dedup_key = link or title
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                art = {
                    "title": title,
                    "link": link,
                    "publishedAt": dt.astimezone(_TZ_CN).isoformat(),
                    "publishedAtUnixMs": int(dt.timestamp() * 1000),
                    "summary": summary,
                }
                if author:
                    art["author"] = author
                articles.append(art)
            articles.sort(key=lambda x: x["publishedAtUnixMs"], reverse=True)
            articles = articles[:max_items]
            if not articles:
                return [], None
            if split_by_author:
                grouped: dict[str, list[dict]] = {}
                for art in articles:
                    a_name = ""
                    tm = re.match(r"^\[([^\]]{1,40})\]\s+(.+)$", art.get("title") or "")
                    if tm:
                        a_name = tm.group(1).strip()
                        art["title"] = tm.group(2).strip()
                    if not a_name:
                        a_name = art.get("author") or name
                    bucket = f"公众号·{a_name}" if not a_name.startswith("公众号·") else a_name
                    grouped.setdefault(bucket, []).append(art)
                out = [
                    {
                        "name": bname,
                        "category": cat,
                        "url": url,
                        "count": len(arts),
                        "articles": arts,
                    }
                    for bname, arts in grouped.items()
                ]
                return out, None
            return [
                {
                    "name": name,
                    "category": cat,
                    "url": url,
                    "count": len(articles),
                    "articles": articles,
                }
            ], None
        except Exception as exc:
            last_exc = exc
            if is_local and optional:
                break
            if attempt == 0:
                time.sleep(1.5)
                continue
    if optional:
        return [], None
    return [], {"source": f"rss:{name}", "url": url, "error": str(last_exc)}


def _fetch_article_excerpt(url: str, max_len: int = 900) -> dict | None:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/html" not in ctype and "application/xhtml" not in ctype:
                return None
            raw = resp.read(1_500_000)
        page = raw.decode("utf-8", "replace")
        title_m = re.search(r"<title[^>]*>([\s\S]*?)</title>", page, flags=re.IGNORECASE)
        og_m = re.search(
            r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
            page,
            flags=re.IGNORECASE,
        )
        title = _strip_html(og_m.group(1) if og_m else (title_m.group(1) if title_m else ""), max_len=160)
        body_html = ""
        # WeChat official account articles use id="js_content"
        wx_m = re.search(r'<div[^>]+id=["\']js_content["\'][^>]*>([\s\S]*?)</div>', page, flags=re.IGNORECASE)
        if wx_m:
            body_html = wx_m.group(1)
        else:
            art_m = re.search(r"<article[^>]*>([\s\S]*?)</article>", page, flags=re.IGNORECASE)
            if art_m:
                body_html = art_m.group(1)
            else:
                paras = re.findall(r"<p[^>]*>([\s\S]*?)</p>", page, flags=re.IGNORECASE)
                body_html = " ".join(paras[:25])
        excerpt = _strip_html(body_html, max_len=max_len)
        if len(excerpt) < 40:
            return None
        return {"url": url, "title": title, "excerpt": excerpt}
    except Exception:
        return None


def enrich_wechat_links(conversations: list[dict], max_links: int = 8) -> list[dict]:
    urls: list[tuple[str, str]] = []
    seen: set[str] = set()
    url_re = re.compile(r"https?://[^\s<>\"'\)\]]+")
    skip_ext = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".mp3", ".pdf", ".zip")
    for conv in conversations:
        cname = conv.get("displayName", "")
        for msg in conv.get("messages", []):
            txt = msg.get("text") or ""
            for raw_url in url_re.findall(txt):
                u = raw_url.rstrip(".,;:!?，。；：！？")
                low = u.lower().split("?")[0]
                if low.endswith(skip_ext) or u in seen:
                    continue
                seen.add(u)
                urls.append((cname, u))
                if len(urls) >= max_links:
                    break
            if len(urls) >= max_links:
                break
        if len(urls) >= max_links:
            break
    if not urls:
        return []
    enriched: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_fetch_article_excerpt, u): (cname, u) for cname, u in urls}
        for fut in concurrent.futures.as_completed(futs):
            cname, _ = futs[fut]
            res = fut.result()
            if res:
                res["fromConversation"] = cname
                enriched.append(res)
    return enriched


def _load_feed_configs(path: str, local_path: str | None = None) -> list[dict]:
    feeds: list[dict] = []
    seen_urls: set[str] = set()
    candidates = [path]
    if local_path:
        candidates.append(local_path)
    else:
        env_local = os.environ.get("SIGNALBRIEF_LOCAL_RSS_CONFIG", "").strip()
        if env_local:
            candidates.append(env_local)
        else:
            sibling = os.path.join(os.path.dirname(os.path.abspath(path)), "rss_sources.local.json")
            candidates.append(sibling)
    for cfg_path in candidates:
        if not cfg_path or not os.path.exists(cfg_path):
            continue
        with open(cfg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for item in data.get("feeds", []):
            if item.get("enabled", True) is False:
                continue
            u = (item.get("url") or "").strip()
            if u and u in seen_urls:
                continue
            if u:
                seen_urls.add(u)
            feeds.append(item)
    return feeds


def through(feeds, end):
    """Drop items scheduled after the collection time, including index results."""
    result = []
    for feed in feeds:
        items = [a for a in feed["articles"] if datetime.fromisoformat(a["publishedAt"]) <= end]
        if items:
            result.append(dict(feed, articles=items, count=len(items)))
    return result


def fetch_rss_feeds(
    hours: float, config_path: str | None = None, local_config_path: str | None = None
) -> tuple[list[dict], list[dict], int]:
    path = config_path or RSS_CONFIG_PATH
    feeds = _load_feed_configs(path, local_path=local_config_path)
    if not feeds:
        return [], [], 0

    as_of = datetime.now(timezone.utc)
    cutoff_utc = as_of - timedelta(hours=hours)
    results = []
    rss_errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        futs = [pool.submit(_fetch_single_source, cfg, cutoff_utc) for cfg in feeds]
        for fut in concurrent.futures.as_completed(futs):
            res_list, err = fut.result()
            if res_list:
                results.extend(res_list)
            if err is not None:
                rss_errors.append(err)
    results = through(results, as_of)
    # Preserve config order (grouped local WeChat feeds keep alphabetical order after public feeds)
    order = {cfg.get("name"): i for i, cfg in enumerate(feeds)}
    results.sort(key=lambda x: (order.get(x["name"], 999), x["name"]))
    if os.path.realpath(path) == os.path.realpath(RSS_CONFIG_PATH):
        import wechat_public
        import brief_exchange
        groups, problems, channels = wechat_public.briefing(as_of, hours)
        seen = wechat_public.links(groups)
        for feed in results:
            if feed["category"] == "wechat_mp":
                items = [a for a in feed["articles"]
                         if brief_exchange.clean_url(a.get("link", "")) not in seen]
                feed.update(articles=items, count=len(items))
        results = groups + [f for f in results if f["count"]]
        return results, rss_errors + problems, len(feeds) + len(channels)
    return results, rss_errors, len(feeds)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sequentially fetch recent messages from WeFlow and merge configured public RSS feeds."
    )
    parser.add_argument("--hours", type=float, default=24.0, help="Lookback window in hours (default: 24)")
    parser.add_argument("--delay", type=float, default=0.15, help="Delay between WeFlow requests in seconds (default: 0.15)")
    parser.add_argument("--no-rss", action="store_true", help="Skip fetching public RSS feeds")
    parser.add_argument(
        "--rss-only",
        action="store_true",
        help="Skip WeFlow/WeChat completely and fetch only public RSS feeds (cloud/fast mode)",
    )
    parser.add_argument(
        "--rss-config",
        default=RSS_CONFIG_PATH,
        help="Path to rss_sources.json",
    )
    parser.add_argument(
        "--local-rss-config",
        default=None,
        help="Optional private rss_sources.local.json (e.g. WeWe-RSS feeds) merged automatically",
    )
    parser.add_argument(
        "--keep-weflow",
        action="store_true",
        help="Do not close WeFlow-Lite after fetching WeChat messages",
    )
    parser.add_argument(
        "--out",
        default=os.path.expanduser(r"~\Documents\DailyBriefing\.latest_raw.json"),
        help="Output JSON file path",
    )
    args = parser.parse_args()

    weflow_closed_after = False
    weflow_status = "skipped_rss_only" if args.rss_only else "ok"
    token_list: list[tuple[str, str]] = []
    now_ms = int(time.time() * 1000)
    start_ms = now_ms - int(args.hours * 3600 * 1000)

    merged_convs: list[tuple[dict, str, str]] = []
    seen_ids: set[str] = set()
    errors: list[dict] = []
    results = []
    total_msgs = 0
    mid_run_healed = False

    if not args.rss_only:
        weflow_ready = False
        try:
            token_list = load_tokens()
        except Exception as exc:
            weflow_status = f"degraded_no_token: {exc}"
            errors.append({"source": "weflow", "stage": "load_tokens", "error": str(exc)})

        if token_list:
            if is_wechat_running is not None and not is_wechat_running():
                weflow_status = "degraded_wechat_not_running"
                errors.append(
                    {
                        "source": "weflow",
                        "stage": "wechat_check",
                        "error": "WeChat (Weixin.exe) is not running; degraded to RSS-only mode.",
                    }
                )
            else:
                try:
                    if ensure_weflow_ready is not None:
                        weflow_ready = ensure_weflow_ready(
                            max_age_minutes=20.0, proactive=True, quiet=False
                        )
                    else:
                        weflow_ready = True

                    if not weflow_ready:
                        weflow_status = "degraded_weflow_unavailable"
                        errors.append(
                            {
                                "source": "weflow",
                                "stage": "ensure_ready",
                                "error": "WeFlow-Lite did not become ready after retries; degraded to RSS-only mode.",
                            }
                        )
                    else:
                        for label, tok in token_list:
                            try:
                                convs = fetch_all_conversations(tok, args.delay)
                                for c in convs:
                                    cid = c.get("id", "")
                                    if cid and cid not in seen_ids:
                                        seen_ids.add(cid)
                                        merged_convs.append((c, tok, label))
                            except Exception as exc:
                                if not mid_run_healed and ensure_weflow_ready is not None:
                                    mid_run_healed = True
                                    if ensure_weflow_ready(force_restart=True, quiet=False):
                                        try:
                                            convs = fetch_all_conversations(tok, args.delay)
                                            for c in convs:
                                                cid = c.get("id", "")
                                                if cid and cid not in seen_ids:
                                                    seen_ids.add(cid)
                                                    merged_convs.append((c, tok, label))
                                            continue
                                        except Exception as exc2:
                                            exc = exc2
                                errors.append({"source": label, "stage": "conversations.list", "error": str(exc)})
                            time.sleep(args.delay)

                        for conv, tok, label in merged_convs:
                            cid = conv.get("id", "")
                            name = conv.get("displayName", cid)
                            time.sleep(args.delay)
                            try:
                                msgs = fetch_recent_messages(tok, cid, start_ms, args.delay)
                            except Exception as exc:
                                if not mid_run_healed and ensure_weflow_ready is not None and "timed out" in str(exc).lower():
                                    mid_run_healed = True
                                    if ensure_weflow_ready(force_restart=True, quiet=False):
                                        try:
                                            msgs = fetch_recent_messages(tok, cid, start_ms, args.delay)
                                        except Exception as exc2:
                                            errors.append({"id": cid, "displayName": name, "source": label, "error": str(exc2)})
                                            continue
                                    else:
                                        errors.append({"id": cid, "displayName": name, "source": label, "error": str(exc)})
                                        continue
                                else:
                                    errors.append({"id": cid, "displayName": name, "source": label, "error": str(exc)})
                                    continue
                            if msgs:
                                total_msgs += len(msgs)
                                results.append({
                                    "id": cid,
                                    "displayName": name,
                                    "kind": conv.get("kind"),
                                    "tokenSource": label,
                                    "count": len(msgs),
                                    "messages": msgs,
                                })
                finally:
                    if not args.keep_weflow and terminate_weflow_processes is not None:
                        if is_weflow_foreground is not None and is_weflow_foreground():
                            print("WeFlow-Lite is in foreground; skipping auto-close.", flush=True)
                        else:
                            killed = terminate_weflow_processes()
                            weflow_closed_after = True
                            if killed:
                                print(f"Auto-closed WeFlow-Lite after fetch ({killed} process(es) stopped).", flush=True)

    linked_articles = enrich_wechat_links(results, max_links=8) if results else []

    rss_results: list[dict] = []
    rss_errors: list[dict] = []
    rss_configured = 0
    if not args.no_rss:
        rss_results, rss_errors, rss_configured = fetch_rss_feeds(
            args.hours, config_path=args.rss_config, local_config_path=args.local_rss_config
        )
    rss_total_articles = sum(f["count"] for f in rss_results)

    payload = {
        "fetchedAt": datetime.now(_TZ_CN).isoformat(),
        "windowHours": args.hours,
        "startTimeUnixMs": start_ms,
        "weflowStatus": weflow_status,
        "weflowClosedAfterFetch": weflow_closed_after,
        "tokenCount": len(token_list),
        "totalConversations": len(merged_convs),
        "activeConversations": len(results),
        "totalMessages": total_msgs,
        "linkedArticlesCount": len(linked_articles),
        "rssConfiguredFeeds": rss_configured,
        "rssActiveFeeds": len(rss_results),
        "rssTotalArticles": rss_total_articles,
        "errors": errors,
        "rssErrors": rss_errors,
        "conversations": results,
        "linkedArticles": linked_articles,
        "rssFeeds": rss_results,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"OK: WeFlow(status={weflow_status}, {len(merged_convs)} convs across {len(token_list)} tokens, {len(results)} active, {total_msgs} msgs, {len(linked_articles)} linked excerpts, {len(errors)} errors, closed={weflow_closed_after}) "
        f"+ RSS({len(rss_results)}/{rss_configured} active feeds, {rss_total_articles} articles, {len(rss_errors)} errors) -> {args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
