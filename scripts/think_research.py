"""Resolve discovery leads to dated, first-party research. Keep all bodies outside Git."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from html.parser import HTMLParser
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from . import think_text
else:
    import think_text

CONFIG = Path(__file__).resolve().parents[1] / "config/think_tanks.json"
# Match research permalinks, not topic, author, store, programme or donation pages.
PATHS = {
    "brookings.edu": r"articles/",
    "csis.org": r"(?:analysis|blogs)/",
    "cfr.org": r"(?:articles|reports|backgrounders|in-brief)/",
    "atlanticcouncil.org": r"(?:blogs|dispatches|in-depth-research-reports)/",
    "carnegieendowment.org": r"(?:[\w-]+/)?(?:research|emissary)/20\d\d/",
    "wilsoncenter.org": r"(?:article|publication)/",
    "rand.org": r"pubs/(?:commentary|research_reports|perspectives|working_papers)/",
    "heritage.org": r"[\w-]+/(?:report|commentary)/",
    "aei.org": r"(?:research-products/report|commentary|economics)/",
    "cato.org": r"(?:blog|policy-analysis|commentary|white-paper|research-briefs-economic-policy)/",
    "piie.com": r"(?:publications|blogs|research/piie-charts)/[^/]*/?20\d\d/",
    "hoover.org": r"research/",
    "cgdev.org": r"(?:publication|blog)/",
    "chathamhouse.org": r"20\d\d/\d\d/",
    "iiss.org": r"(?:online-analysis|research-paper)/",
    "rusi.org": r"explore-our-research/publications/[\w-]+/",
    "odi.org": r"en/(?:insights|publications)/",
    "sipri.org": r"(?:publications|commentary)/(?:[\w-]+/)?20\d\d/",
    "bruegel.org": r"(?:analysis|working-paper|policy-brief|policy-contribution)/",
    "kielinstitut.de": r"publications/",
    "dgap.org": r"(?:en|de)/(?:research|forschung)/",
    "swp-berlin.org": r"(?:en/publication|publikation)/",
    "idos-research.de": r"(?:en/)?(?:publications|publikationen)/[\w-]+/",
    "ifri.org": r"(?:en|fr)/(?:studies|etudes|briefings|papers|notes)/",
    "lowyinstitute.org": r"(?:publications|the-interpreter)/",
    "orfonline.org": r"(?:research|expert-speak|publications)/",
    "cass.cn": r"xueshuchengguo/[\w-]+/20\d{4}/",
}
BAD = re.compile(r"/(?:events?|podcasts?|videos?|donate|cart|awards?|bookstore|webinars?)(?:/|$)|"
                 r"obituary|in-memoriam|honours-list|contributor-guidelines|mourns-passing|"
                 r"podcast|episode-\d|newsletter|\.pdf$", re.I)
PAGES = {"cass.cn": "https://cass.cn/", "carnegieendowment.org": "https://carnegieendowment.org/",
         "odi.org": "https://odi.org/en/", "ifri.org": "https://www.ifri.org/en"}
LEAD_PATH = {"brookings.edu": "articles", "csis.org": "analysis", "cfr.org": "articles",
             "cato.org": "blog", "aei.org": "commentary"}
LOOKBACK_DAYS = 14
MAX_PAGES = 6


def official(url, domain):
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return (parts.scheme == "https" and (host == domain or host.endswith("." + domain))
                and parts.netloc.lower() in (host, host + ":443") and not parts.query
                and "\\" not in url and not re.search(r"[\x00-\x20]", url))
    except ValueError:
        return False


def article_url(url, domain):
    if not official(url, domain):
        return False
    path = urlsplit(url).path
    return (domain in PATHS and bool(re.match("/" + PATHS[domain] + r"[^/]", path, re.I))
            and not BAD.search(path)
            and len(path.rstrip("/").split("/")[-1]) >= 7)


class SafeRedirect(HTTPRedirectHandler):
    def __init__(self, domain):
        self.domain = domain

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not official(newurl, self.domain):
            raise ValueError("external redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, domain, pdf=False):
    if not official(url, domain):
        raise ValueError("not first party")
    limit = 12_000_000 if pdf else 3_500_000
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; SignalBrief/1.0; public research reader)"})
    with build_opener(SafeRedirect(domain)).open(req, timeout=9) as response:
        final = response.geturl().split("#")[0]
        data = response.read(limit + 1)
        if len(data) > limit or not official(final, domain):
            raise ValueError("oversize or invalid response")
        if pdf:
            if not data.startswith(b"%PDF-"):
                raise ValueError("not a PDF")
            return final, data
        if response.headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
            raise ValueError("not HTML")
        return final, data.decode(response.headers.get_content_charset() or "utf-8", "replace")


class Links(HTMLParser):
    def __init__(self, base, domain):
        super().__init__()
        self.base, self.domain = base, domain
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            url = urljoin(self.base, (dict(attrs).get("href") or "").strip()).split("#")[0]
            if article_url(url, self.domain) and url not in self.urls:
                self.urls.append(url)


def slug(title):
    return re.sub("[^a-z0-9]+", "-", title.lower().replace("’", "").replace("'", "")).strip("-")


def candidates(domain, leads, homepage):
    # A guessed permalink is never a citation. It must resolve on-site and match the headline.
    links = {}
    for item in leads:
        url = item["link"].split("#")[0]
        if article_url(url, domain):
            links[url] = ("feed", "")
        elif urlsplit(url).hostname == "news.google.com" and domain in LEAD_PATH:
            title = item["title"].rsplit(" - ", 1)[0]
            path = slug(title)
            if len(path) > 18 and len(links) < 3:
                target = f"https://www.{domain}/{LEAD_PATH[domain]}/{path}"
                if domain in ("brookings.edu", "aei.org"):
                    target += "/"
                links[target] = ("index-match", title)
    for url in homepage:
        links.setdefault(url, ("official", ""))
    return list(links.items())[:MAX_PAGES]


def pdf_text(blob):
    # Prefer the system reader. An absent parser is a visible gap, never a full-text hit.
    if shutil.which("pdftotext"):
        cmd = ["pdftotext", "-f", "1", "-l", "80", "-enc", "UTF-8", "-", "-"]
    elif find_spec("pypdf"):
        cmd = [sys.executable, "-IB", "-c",
               "import io,sys,pypdf; p=pypdf.PdfReader(io.BytesIO(sys.stdin.buffer.read())); "
               "print('\\n\\n'.join(page.extract_text() for page in p.pages[:80]))"]
    else:
        raise ValueError("PDF reader unavailable")
    proc = subprocess.run(cmd, input=blob, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=18, check=True, env={"PATH": os.environ.get("PATH", "")})
    return proc.stdout.decode("utf-8", "replace").strip()[:350_000]


def strong_body(text):
    return len(" ".join(text.split())) >= 1200 or len(re.findall("[\u4e00-\u9fff]", text)) >= 600


def in_window(value, now, hours):
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if when.date() > now.date() or (when.tzinfo and when > now):
        raise ValueError("future publication")
    return bool(when.tzinfo and now - timedelta(hours=hours) <= when)


def read_article(domain, url, origin, headline, now, hours):
    final, html = fetch(url, domain)
    if not article_url(final, domain):
        raise ValueError("not an article URL")
    doc = think_text.extract(html, final)
    if not doc.get("title") or doc.get("kind") == "other":
        raise ValueError("not research")
    if headline and SequenceMatcher(None, slug(doc["title"]), slug(headline)).ratio() < .86:
        raise ValueError("headline mismatch")
    published = doc.get("publishedAt")
    if not published:
        raise ValueError("undated")
    current = in_window(published, now, hours)
    age = (now.date() - datetime.fromisoformat(published.replace("Z", "+00:00")).date()).days
    if not current and age > LOOKBACK_DAYS:
        if not doc.get("updatedAt") or not in_window(doc["updatedAt"], now, hours):
            raise ValueError("outside background window")
    text, source = doc.get("text", ""), "html"
    if doc.get("pdf") and (not strong_body(text) or
                           (doc["kind"] == "research" and len(text) < 2400)):
        pdf, blob = fetch(urljoin(final, doc["pdf"]), domain, pdf=True)
        text, source = pdf_text(blob), "pdf"
        # Avoid accidentally using a cited paper as the article itself.
        words = set(w for w in slug(doc["title"]).split("-") if len(w) > 3)
        if len(words & set(slug(text[:3200]).split("-"))) < max(2, len(words) // 2):
            raise ValueError("PDF title mismatch")
        doc["pdf"] = pdf
    else:
        doc.pop("pdf", None)
    if not strong_body(text):
        raise ValueError("no substantive text")
    return dict(doc, link=final, domain=domain, text=text, via=origin, bodyType=source,
                window="current" if current else "background")


def collect_domain(cfg, leads, now, hours):
    domain = cfg["domain"]
    stats = {"domain": domain, "name": cfg["name"], "leads": len(leads), "discovered": 0,
             "tried": 0, "bodies": 0, "current": 0, "gaps": {}}
    items = []

    def gap(exc):
        code = getattr(exc, "code", None)
        reason = ("HTTP " + str(code) if code else
                  str(exc) if type(exc) is ValueError and len(str(exc)) < 45 else type(exc).__name__)
        stats["gaps"][reason] = stats["gaps"].get(reason, 0) + 1

    pages = []
    try:
        home, html = fetch(PAGES.get(domain, f"https://www.{domain}/"), domain)
        parser = Links(home, domain)
        parser.feed(html)
        pages = parser.urls
        stats["discovered"] = len(pages)
        if not pages:
            gap(ValueError("no research links on homepage"))
    except Exception as exc:
        gap(exc)
        if getattr(exc, "code", None) in (403, 429):
            return stats, items
    for url, (origin, title) in candidates(domain, leads, pages):
        stats["tried"] += 1
        try:
            item = read_article(domain, url, origin, title, now, hours)
            if any(a["link"] == item["link"] or a["title"] == item["title"] for a in items):
                continue
            items.append(dict(item, institution=cfg["name"]))
        except Exception as exc:
            gap(exc)
            if getattr(exc, "code", None) in (403, 429):
                break
    stats["bodies"] = len(items)
    stats["current"] = sum(a["window"] == "current" for a in items)
    return stats, items


def enrich(raw, sources):
    now = datetime.fromisoformat(raw["fetchedAt"])
    leads = {f["name"].removesuffix("（Google News 索引）"): f["articles"] for f in raw["rssFeeds"]}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda c: collect_domain(c, leads.get(c["name"], []), now,
                                                         raw["windowHours"]), sources))
    stats = [s for s, _ in results]
    docs = [doc for _, items in results for doc in items]
    docs.sort(key=lambda d: (d["window"] == "current", d["publishedAt"][:10]), reverse=True)
    raw["deepResearch"] = dict(articles=docs, coverage=stats, backgroundDays=LOOKBACK_DAYS)
    return raw


def summary(raw):
    research = raw["deepResearch"]
    docs = research["articles"]
    current = [a for a in docs if a["window"] == "current"]
    missing = [s["name"] for s in research["coverage"] if not s["bodies"]]
    return (f'官网正文候选 {len(docs)} 篇，来自 {len(research["coverage"])-len(missing)} 家。'
            f'窗口内首发 {len(current)} 篇，背景 {len(docs)-len(current)} 篇。'
            f'未取得合格正文的机构 {len(missing)} 家（含无近期稿）{"、".join(missing)}')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True, help="Private think.json")
    parser.add_argument("--url", action="append", default=[], help="Supplemental official article URL")
    args = parser.parse_args()
    raw = json.loads(args.raw.read_text(encoding="utf-8"))
    sources = json.loads(CONFIG.read_text(encoding="utf-8"))
    if not args.url:
        enrich(raw, sources)
    else:
        for url in args.url:
            cfg = next((s for s in sources if article_url(url, s["domain"])), None)
            if not cfg:
                parser.error("Expected an approved first-party article URL")
            item = read_article(cfg["domain"], url, "supplement", "", datetime.fromisoformat(raw["fetchedAt"]),
                                raw["windowHours"])
            docs = raw["deepResearch"]["articles"]
            if not any(d["link"] == item["link"] for d in docs):
                docs.append(dict(item, institution=cfg["name"]))
                stat = next(s for s in raw["deepResearch"]["coverage"] if s["domain"] == cfg["domain"])
                stat["bodies"] += 1
                stat["current"] += int(item["window"] == "current")
                stat["tried"] += 1
    args.raw.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    print(summary(raw))
