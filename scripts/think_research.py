"""Resolve discovery leads to dated, first-party research. Keep all bodies outside Git."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from email.utils import parsedate_to_datetime
from html import escape, unescape
from xml.etree import ElementTree
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from html.parser import HTMLParser
from http.client import IncompleteRead
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.error import URLError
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
    "aei.org": r"(?:research-products/(?:report|working-paper)|commentary|economics|"
               r"social-cultural-and-constitutional-studies|domestic-policy|foreign-and-defense-policy)/",
    "cato.org": r"(?:blog|policy-analysis|commentary|white-paper|research-briefs-economic-policy)/",
    "piie.com": r"(?:publications|blogs|research/piie-charts)/[^/]*/?20\d\d/",
    "hoover.org": r"(?:plus/)?research/",
    "cgdev.org": r"(?:publication|blog)/",
    "chathamhouse.org": r"(?:20\d\d/\d\d|publications/the-world-today/20\d\d-\d\d)/",
    "iiss.org": r"(?:online-analysis|research-paper)/",
    "rusi.org": r"explore-our-research/publications/[\w-]+/",
    "odi.org": r"en/(?:insights|publications)/",
    "sipri.org": r"(?:publications|commentary)/(?:[\w-]+/)?20\d\d/",
    "bruegel.org": r"(?:analysis|working-paper|policy-brief|policy-contribution|first-glance)/",
    "kielinstitut.de": r"(?:publications|de/publikationen)/",
    "dgap.org": r"(?:en/research/publications|de/forschung/publikationen)/",
    "swp-berlin.org": r"(?:en/publication|publikation)/",
    "idos-research.de": r"(?:en/)?[\w-]+/article/",
    "ifri.org": r"(?:en|fr)/(?:studies|etudes|briefings|papers|notes|editoriaux)/",
    "lowyinstitute.org": r"(?:publications|the-interpreter)/",
    "orfonline.org": r"(?:research|expert-speak|publications)/",
    "cass.cn": r"xueshuchengguo/[\w-]+/20\d{4}/",
}
BAD = re.compile(r"/(?:events?|podcasts?|videos?|donate|cart|awards?|bookstore|webinars?)(?:/|$)|"
                 r"obituary|in-memoriam|honours-list|contributor-guidelines|mourns-passing|"
                 r"podcast|episode-\d|newsletter|swp-webmonitor|/external-publications/|"
                 r"/(?:archive|acknowledgments|references|executive-summary)/?$|\.pdf$", re.I)
PAGES = {"cass.cn": "https://cass.cn/", "carnegieendowment.org": "https://carnegieendowment.org/",
         "odi.org": "https://odi.org/en/", "ifri.org": "https://www.ifri.org/en"}
LEAD_PATH = {"brookings.edu": "articles", "csis.org": "analysis", "cfr.org": "articles",
             "cato.org": "blog", "aei.org": "commentary"}
LOOKBACK_DAYS = 14
WEEK_HOURS = 7 * 24
IN_WEEK = ("current", "week_date")
ARCHIVE_DAYS = 90
MAX_PAGES = 18
DIRECT_PDF = {"cgdev.org": "/sites/default/files/", "heritage.org": "/sites/default/files/",
              "bruegel.org": "/sites/default/files/",
              "cato.org": "/sites/cato.org/files/", "iiss.org": "/globalassets/",
              "ifri.org": "/sites/default/files/", "dgap.org": "/system/files/article_pdfs/",
              "chathamhouse.org": "/sites/default/files/", "aei.org": "/wp-content/uploads/"}
PROJECTS = {
    "dgap.org": ("internationalepolitik.de", r"/de/[a-z0-9-]{15,}", "Internationale Politik"),
    "aei.org": ("www.criticalthreats.org", r"/analysis/[\w-]{15,}", "Critical Threats Project"),
    "cato.org": ("humanprogress.org", r"/[a-z0-9-]{15,}/", "Human Progress"),
    "ifri.org": ("politique-etrangere.com", r"/20\d\d/\d\d/\d\d/[\w%-]+/", "Politique étrangère"),
}


def official(url, domain):
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return (parts.scheme == "https" and (host == domain or host.endswith("." + domain)
                or domain in PROJECTS and host == PROJECTS[domain][0])
                and parts.netloc.lower() in (host, host + ":443") and not parts.query
                and "\\" not in url and not re.search(r"[\x00-\x20]|%2e|%2f|%5c|/\.\.?/", url, re.I))
    except ValueError:
        return False


def article_url(url, domain):
    if not official(url, domain):
        return False
    path = urlsplit(url).path
    if domain in PROJECTS and urlsplit(url).hostname == PROJECTS[domain][0]:
        return bool(re.fullmatch(PROJECTS[domain][1], path) and not BAD.search(path)
                    and not re.search("joyeux-noel|top-10-des-articles|nouveau-numero", path))
    if domain in DIRECT_PDF and path.startswith(DIRECT_PDF[domain]) and path.lower().endswith(".pdf"):
        return True
    return (domain in PATHS and bool(re.match("/" + PATHS[domain] + r"[^/]", path, re.I))
            and not BAD.search(path)
            and len(path.rstrip("/").split("/")[-1]) >= 7)


CHAPTER = "https://www.canninghouse.org/canning-insights/latam-outlook-2027"
PARTNER_PDFS = {
    "iiss.org": "https://www.canninghouse.org/storage/uploads/Canning%20House%20LatAm%20Report%202027_bzxzj.pdf",
    "dgap.org": "https://institutdelors.eu/content/uploads/2026/12/DGAP-Policy-Brief_No-28_DEC-26_8pp.pdf",
}


def allowed_resource(url, domain, pdf):
    return (official(url, domain) or
            (pdf and url == PARTNER_PDFS.get(domain)) or
            (pdf and domain == "iiss.org" and re.fullmatch(
                r"https://eu-asean\.eu/wp-content/uploads/20\d\d/\d\d/EU-ABC_iiss_[\w-]+\.pdf", url))
            or (pdf and domain == "hoover.org" and think_text.hoover_document(urlsplit(url))))


class SafeRedirect(HTTPRedirectHandler):
    def __init__(self, domain, pdf=False):
        self.domain = domain
        self.pdf = pdf

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_resource(newurl, self.domain, self.pdf):
            raise ValueError("external redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, domain, pdf=False, catalog=False):
    try:
        return _fetch(url, domain, pdf, catalog)
    except (TimeoutError, ConnectionResetError, IncompleteRead, URLError) as exc:
        if not isinstance(getattr(exc, "reason", exc), (TimeoutError, ConnectionResetError, IncompleteRead)):
            raise
        time.sleep(.6)
        return _fetch(url, domain, pdf, catalog)


def _fetch(url, domain, pdf, catalog):
    if not allowed_resource(url, domain, pdf):
        raise ValueError("not first party")
    limit = 22_000_000 if pdf else 6_000_000 if catalog else 3_500_000
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; SignalBrief/1.0; public research reader)"})
    with build_opener(SafeRedirect(domain, pdf)).open(req, timeout=14 if pdf else 9) as response:
        final = response.geturl().split("#")[0]
        data = response.read(limit + 1)
        if len(data) > limit or not allowed_resource(final, domain, pdf):
            raise ValueError("oversize or invalid response")
        expected = response.headers.get("Content-Length", "")
        if expected.isdigit() and len(data) < int(expected):
            raise IncompleteRead(data, int(expected) - len(data))
        if pdf:
            if not data.startswith(b"%PDF-"):
                raise ValueError("not a PDF")
            return final, data
        if not catalog and response.headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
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
            if (article_url(url, self.domain) and not url.lower().endswith(".pdf")
                    and url not in self.urls):
                self.urls.append(url)


def slug(title):
    return re.sub("[^a-z0-9]+", "-", title.lower().replace("’", "").replace("'", "")).strip("-")


def candidates(domain, leads, homepage):
    # A guessed permalink is never a citation. It must resolve on-site and match the headline.
    links = {}
    for item in leads:
        url = item["link"].split("#")[0]
        if article_url(url, domain) and not url.lower().endswith(".pdf"):
            links[url] = ("feed", "")
        elif urlsplit(url).hostname == "news.google.com" and domain in LEAD_PATH:
            title = item["title"].rsplit(" - ", 1)[0]
            path = slug(title)
            if len(path) > 18 and len(links) < 3:
                target = f"https://www.{domain}/{LEAD_PATH[domain]}/{path}"
                if domain in ("brookings.edu", "aei.org"):
                    target += "/"
                links[target] = ("index-match", title)
    order = interleave([list(links), homepage])
    for url in homepage:
        links.setdefault(url, ("official", ""))
    return [(url, links[url]) for url in order[:MAX_PAGES]]


def pdf_text(blob, first=1, last=240):
    if not (type(first) is type(last) is int and 1 <= first <= last <= 240):
        raise ValueError("invalid page range")
    # Prefer the system reader. An absent parser is a visible gap, never a full-text hit.
    if shutil.which("pdftotext"):
        cmd = ["pdftotext", "-f", str(first), "-l", str(last), "-enc", "UTF-8", "-", "-"]
    elif find_spec("pypdf"):
        cmd = [sys.executable, "-IB", "-c",
               "import io,sys,pypdf; p=pypdf.PdfReader(io.BytesIO(sys.stdin.buffer.read())); "
               f"print('\\n\\n'.join(page.extract_text() for page in p.pages[{first-1}:{last}]))"]
    else:
        raise ValueError("PDF reader unavailable")
    proc = subprocess.run(cmd, input=blob, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=32, check=True, env={"PATH": os.environ.get("PATH", "")})
    return proc.stdout.decode("utf-8", "replace").strip()[:1000000]


def strong_body(text):
    return len(" ".join(text.split())) >= 1200 or len(re.findall("[\u4e00-\u9fff]", text)) >= 600


def in_window(value, now, hours):
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if (when > now if when.tzinfo else when.date() > now.date()):
        raise ValueError("future publication")
    return bool(when.tzinfo and now - timedelta(hours=hours) <= when)


def classify(stamp, now, hours, updated="", archive=False):
    if re.fullmatch(r"\d{4}-\d\d", stamp):
        month = datetime.strptime(stamp, "%Y-%m").date()
        if month > now.date() or month < (now.date() - timedelta(days=ARCHIVE_DAYS)).replace(day=1):
            raise ValueError("outside archive")
        if archive:
            return "archive"
        raise ValueError("month only")
    if in_window(stamp, now, hours):
        return "current"
    age = (now.date() - datetime.fromisoformat(stamp.replace("Z", "+00:00")).date()).days
    # At day precision the partial first day of a rolling week is ambiguous.
    # Never manufacture midnight or treat a revised paper as a new publication.
    if hours == WEEK_HOURS and re.fullmatch(r"\d{4}-\d\d-\d\d", stamp) and 0 <= age < 7:
        return "week_date"
    if age <= LOOKBACK_DAYS or (updated and in_window(updated, now, hours)):
        return "background"
    if archive and age <= ARCHIVE_DAYS:
        return "archive"
    raise ValueError("outside background window")


def tokens(s):
    normalized = unicodedata.normalize("NFKD", s.lower())
    return {w for w in re.findall(r"[a-z0-9]+", "".join(c for c in normalized
                                                        if not unicodedata.combining(c))) if len(w) > 3}


def read_pdf(domain, url, title):
    pdf, blob = fetch(url, domain, pdf=True)
    text = pdf_text(blob)
    words = tokens(title)
    if len(words & tokens(text[:4200])) < max(2, (len(words) + 1) // 2):
        raise ValueError("PDF title mismatch")
    if not strong_body(text):
        raise ValueError("no substantive text")
    return pdf, text


def direct_report(domain, record, now, hours):
    link, title, stamp = (record[k] for k in ("link", "title", "publishedAt"))
    if not article_url(link, domain) or not link.lower().endswith(".pdf"):
        raise ValueError("unapproved PDF")
    if not re.fullmatch(r"\d{4}-\d\d(?:-\d\d)?", stamp):
        raise ValueError("need original publication date")
    from_index = record.get("catalog", "").startswith("https://ideas.repec.org/")
    window = classify(stamp, now, hours, archive=True)
    pdf, text = read_pdf(domain, link, title)
    if not article_url(pdf, domain):
        raise ValueError("unapproved PDF redirect")
    head = text[:5500]
    if stamp[:4] not in head or not (tokens(record["author"]) & tokens(head)):
        raise ValueError("PDF metadata mismatch")
    if domain == "heritage.org":
        full_date = datetime.strptime(stamp, "%Y-%m-%d")
        if not re.search(rf"{full_date:%B}\s+0?{full_date.day},\s+{full_date.year}", head, re.I):
            raise ValueError("PDF date mismatch")
    if from_index:
        # An index date can be later than the publication month printed on the report.
        match = re.search(r"(?i)\b(January|February|March|April|May|June|July|August|"
                          r"September|October|November|December)\s+(20\d\d)\b", head)
        if match:
            stamp = datetime.strptime(" ".join(match.groups()), "%B %Y").strftime("%Y-%m")
        else:
            stamp = stamp[:7]
        window = classify(stamp, now, hours, archive=True)
    elif window == "week_date" and not record.get("catalog"):
        # An ad-hoc date without a publisher page must be printed on the report.
        date = datetime.fromisoformat(stamp)
        if not re.search(rf"\b(?:{date:%B}\s+0?{date.day},?\s+{date.year}|"
                         rf"0?{date.day}\s+{date:%B}\s+{date.year}|{stamp})\b", head, re.I):
            raise ValueError("PDF date not confirmed")
    return dict(title=title, author=record["author"], publishedAt=stamp, updatedAt="",
                link=pdf, pdf=pdf, domain=domain, bodyType="pdf", kind="research",
                text=text, via="report", window=window)


def deposited_report(domain, record, now):
    # Pin exact bytes and verify attribution. A contributed chapter is not the whole volume.
    chapter = domain == "iiss.org" and record["pdf"] == PARTNER_PDFS["iiss.org"]
    markers = {"iiss.org": ["International Institute for Strategic Studies"],
               "dgap.org": ["DGAP", "German Council on Foreign Relations"],
               "wilsoncenter.org": ["Wilson Center", "Duncan Wood"]}
    if chapter:
        markers[domain] = ["Irene Mia", "Fernanda Rios Herrera", "IISS", "Security Outlook"]
    if (domain not in markers or (record["link"] != CHAPTER if chapter else not article_url(record["link"], domain))
            or record.get("pages") != ([109, 121] if chapter else None)
            or not allowed_resource(record["pdf"], domain, True)):
        raise ValueError("unapproved deposit")
    in_window(record["publishedAt"], now, 24)
    final, blob = fetch(record["pdf"], domain, pdf=True)
    if final != record["pdf"] or hashlib.sha256(blob).hexdigest() != record["sha256"]:
        raise ValueError("deposit changed")
    text = pdf_text(blob, *record.get("pages", []))
    head = " ".join(text[:3000].split()).casefold()
    if (not strong_body(text) or not tokens(record["title"]).issubset(tokens(head))
            or not all(m.casefold() in head for m in markers[domain])):
        raise ValueError("unverified deposit")
    return dict(record, text=text, domain=domain, updatedAt="", via="deposit", kind="research",
                bodyType="pdf", window="repository")


def read_article(domain, url, origin, headline, now, hours, *, archive=False, embedded=None):
    final, html = (url, embedded) if embedded else fetch(url, domain)
    if not article_url(final, domain):
        raise ValueError("not an article URL")
    doc = think_text.extract(html, final)
    if not doc.get("title") or doc.get("kind") == "other":
        raise ValueError("not research")
    if domain in PROJECTS and urlsplit(final).hostname == PROJECTS[domain][0]:
        doc["project"] = PROJECTS[domain][2]
    if domain == "idos-research.de" and not doc.get("pdf"):
        raise ValueError("no report file")
    if headline and SequenceMatcher(None, slug(doc["title"]), slug(headline)).ratio() < .86:
        raise ValueError("headline mismatch")
    published = doc.get("publishedAt")
    if not published:
        raise ValueError("undated")
    window = classify(published, now, hours, doc.get("updatedAt"), archive)
    text, source = doc.get("text", ""), "html"
    have_text = strong_body(text)
    if doc.get("pdf") and (not have_text or doc["kind"] == "research" or len(text) < 3500):
        try:
            doc["pdf"], text = read_pdf(domain, urljoin(final, doc["pdf"]), doc["title"])
            source = "pdf"
        except Exception as exc:
            if (not have_text or getattr(exc, "code", None) == 429 or
                    (doc["kind"] == "research" and len(text) < 5500)):
                raise
            doc.pop("pdf", None)
            doc["pdfGap"] = True
    else:
        doc.pop("pdf", None)
    if not strong_body(text):
        raise ValueError("no substantive text")
    return dict(doc, link=final, domain=domain, text=text, via=origin, bodyType=source, window=window)


def catalog_entries(domain, base, html):
    """Only publisher full-content feeds can supply prose. Sitemap lastmod is a hint, never a date."""
    if not re.search(r"<(?:rss|urlset)\b", html[:1000], re.I):
        parser = Links(base, domain)
        parser.feed(html)
        return parser.urls, {}
    if "<!DOCTYPE" in html.upper() or "<!ENTITY" in html.upper():
        raise ValueError("unsupported XML")
    if urlsplit(base).hostname == "politique-etrangere.com":
        html = re.sub(r"&(?:eacute|egrave|rsquo|nbsp);", lambda m: unescape(m[0]), html)
    root = ElementTree.fromstring(html)
    if root.tag.endswith("urlset"):
        urls = []
        for node in root.findall("{*}url"):
            url = node.findtext("{*}loc", "").strip()
            if article_url(url, domain) and not url.lower().endswith(".pdf"):
                key = node.findtext("{*}lastmod", "")
                if domain == "carnegieendowment.org":
                    key = re.search(r"/research/(\d{4}/\d{2})/", url)
                    if not key:
                        continue
                    key = key[1]
                urls.append((key, url))
        return [u for _, u in sorted(urls, key=lambda x: x[0], reverse=True)[:40]], {}
    urls, embedded = [], {}
    for item in root.iter("item"):
        url = item.findtext("link", "").split("#")[0].strip()
        if domain == "idos-research.de":
            host = "https://www.idos-research.de"
            if url.startswith(host + host + "/"):
                url = url[len(host):]
        if not article_url(url, domain) or url.lower().endswith(".pdf"):
            continue
        title = item.findtext("title", "").strip()
        if domain == "heritage.org" and "/commentary/" in urlsplit(url).path:
            content = item.findtext("description", "")
        elif domain == "chathamhouse.org":
            content = item.findtext("description", "")
            if not re.search(r"<span>(Expert comment|The World Today|Research paper|Briefing paper)</span>",
                             content[:750], re.I):
                continue
        else:
            content = item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded", "")
        urls.append(url)
        # A teaser, even a long one, never replaces a report PDF.
        journal_review = (domain == "ifri.org" and urlsplit(base).hostname == "politique-etrangere.com"
                          and urlsplit(url).hostname == "politique-etrangere.com"
                          and "Cette recension" in content[:350] and "dans son intégralité" not in content)
        if ((domain in ("aei.org", "chathamhouse.org", "heritage.org") or journal_review)
                and title and len(content) > 2800
                and (domain != "heritage.org" or "/commentary/" in urlsplit(url).path)
                and content.count("<p") >= 7 and "/research-products/" not in url
                and not re.search(r"read (?:the )?(?:full|more)|continue reading|\[\s*…\s*\]", content, re.I)):
            try:
                stamp = parsedate_to_datetime(item.findtext("pubDate", ""))
            except (TypeError, ValueError, OverflowError):
                continue
            author = item.findtext("{http://purl.org/dc/elements/1.1/}creator", "")
            embedded[url] = (f'<meta property="article:published_time" content="{stamp.isoformat()}">'
                             f'<meta name="author" content="{escape(author)}"><h1>{escape(title)}</h1>'
                             f'<article>{content}</article>')
    return urls, embedded


def wilson_leads(cutoff):
    """Read dated article cards directly. A missing/invalid catalog must not imply a quiet week."""
    domain = "wilsoncenter.org"
    base, html = fetch("https://www.wilsoncenter.org/insight-analysis", domain, catalog=True)
    found = {}
    for block in re.findall(r"<article\b[^>]*>(.*?)</article>", html, re.I | re.S):
        heading = re.search(r"<h2\b[^>]*>(.*?)</h2>", block, re.I | re.S)
        if not heading:
            continue
        links = Links(base, domain)
        links.feed(heading[1])
        if not links.urls:
            continue
        date = re.search(r"""<time\b[^>]*\bdatetime=["']([^"']+)""", block, re.I)
        title = " ".join(unescape(re.sub(r"<[^>]*>", "", heading[1])).split())
        if not (date and title):
            raise ValueError("undated Wilson catalog card")
        stamp = datetime.fromisoformat(date[1].replace("Z", "+00:00"))
        if not stamp.tzinfo:
            raise ValueError("ambiguous Wilson timestamp")
        url = links.urls[0]
        found[url] = dict(link=url, title=title, summary="", publishedAt=stamp.isoformat(),
                          publishedAtUnixMs=int(stamp.timestamp() * 1000))
    if not found:
        raise ValueError("no dated Wilson articles")
    return [d for d in found.values() if d["publishedAtUnixMs"] >= cutoff.timestamp()*1000]


def interleave(groups):
    queue = {}
    for index in range(max(map(len, groups), default=0)):
        for group in groups:
            if index < len(group):
                queue[group[index]] = None
    return list(queue)


def related_articles(domain, base, html):
    """Follow only the most recent official newsroom links to publication records."""
    if domain != "kielinstitut.de" or urlsplit(base).path != "/media/news/":
        return []
    found = {}
    for link in re.findall(r"""<a\b[^>]*?\bhref=["']([^"'#?]+)["']""", html, re.I):
        url = urljoin(base, link)
        if official(url, domain) and re.fullmatch(r"/media/news/[\w-]{15,}/?", urlsplit(url).path):
            found[url] = None
    return list(found)[:4]


def count_items(stats, items):
    stats["bodies"] = sum(a["window"] in (*IN_WEEK, "background") for a in items)
    stats["current"] = sum(a["window"] == "current" for a in items)
    stats["weekDate"] = sum(a["window"] == "week_date" for a in items)
    stats["week"] = stats["current"] + stats["weekDate"]
    stats["weekPDF"] = sum(a["window"] in IN_WEEK and a["bodyType"] == "pdf" for a in items)
    stats["weekReview"] = sum(a["window"] in IN_WEEK and a.get("kind") == "review" for a in items)
    stats["weekResearchPDF"] = sum(a["window"] in IN_WEEK and a.get("kind") == "research"
                                   and a["bodyType"] == "pdf" for a in items)
    stats["archive"] = sum(a["window"] == "archive" for a in items)
    stats["repository"] = sum(a["window"] == "repository" for a in items)
    stats["pdf"] = sum(a["bodyType"] == "pdf" for a in items)
    stats["publisherFeed"] = sum(a["via"] == "publisher-feed" for a in items)
    stats["project"] = sum(bool(a.get("project")) for a in items)


def collect_domain(cfg, leads, now, hours):
    domain = cfg["domain"]
    stats = {"domain": domain, "name": cfg["name"], "leads": len(leads), "discovered": 0,
             "tried": 0, "bodies": 0, "current": 0, "archive": 0, "pdf": 0, "gaps": {}}
    items = []
    deadline = time.monotonic() + 125

    def gap(exc):
        code = getattr(exc, "code", None)
        reason = ("HTTP " + str(code) if code else
                  str(exc) if type(exc) is ValueError and re.fullmatch(r"[\w -]{1,42}", str(exc))
                  else type(exc).__name__)
        stats["gaps"][reason] = stats["gaps"].get(reason, 0) + 1

    def add(item):
        for a in items:
            if (a["link"] == item["link"] or a["title"].casefold() == item["title"].casefold()
                    or item.get("pdf") and item["pdf"] == a.get("pdf")):
                if (item["via"] == "report" and a["bodyType"] == "html"
                        and a["publishedAt"][:10] == item["publishedAt"][:10]):
                    a.update(text=item["text"], bodyType="pdf", pdf=item["pdf"], kind="research")
                return
        items.append(dict(item, institution=cfg["name"]))
        if item.get("pdfGap"):
            gap(ValueError("PDF unavailable - HTML retained"))

    home = cfg.get("home") or PAGES.get(domain, f"https://www.{domain}/")
    groups, embedded = [], {}
    limited = False
    catalogs = [""] + cfg.get("catalogs", [])
    for path in catalogs:
        try:
            base, html = fetch(urljoin(home, path), domain, catalog=True)
            if path == "/media/news/":
                catalogs.extend(related_articles(domain, base, html))
            links, full = catalog_entries(domain, base, html)
            if not links:
                gap(ValueError("no research links"))
            else:
                groups.append(links)
                embedded.update(full)
        except Exception as exc:
            gap(exc)
            if getattr(exc, "code", None) == 429:
                limited = True
                break
    pages = list(dict.fromkeys(u for u in cfg.get("articles", []) if article_url(u, domain)))
    pages = list(dict.fromkeys(pages + interleave(groups)))
    stats["discovered"] = len(pages)
    denied = {}
    for url, (origin, title) in candidates(domain, leads, pages):
        if limited or time.monotonic() > deadline:
            break
        body = embedded.get(url)
        if not body and denied.get(urlsplit(url).hostname, 0) >= 2:
            continue
        stats["tried"] += 1
        try:
            add(read_article(domain, url, "publisher-feed" if body else origin, title, now, hours,
                             archive=True, embedded=body))
        except Exception as exc:
            gap(exc)
            code = getattr(exc, "code", None)
            if code == 429:
                limited = True
            elif code == 403:
                host = urlsplit(url).hostname
                denied[host] = denied.get(host, 0) + 1
        if not body:
            time.sleep(.25)

    reports = list(cfg.get("reports", []))
    if not limited and domain == "cgdev.org":
        try:
            if __package__:
                from . import think_repec
            else:
                import think_repec
            reports.extend(think_repec.discover())
        except Exception as exc:
            gap(exc)
    seen = {a["pdf"] for a in items if a.get("pdf")}
    for report in reports:
        if limited or time.monotonic() > deadline:
            break
        if report["link"] in seen or report["publishedAt"][:7] < (now - timedelta(days=ARCHIVE_DAYS)).strftime("%Y-%m"):
            continue
        seen.add(report["link"])
        stats["tried"] += 1
        try:
            add(direct_report(domain, report, now, hours))
        except Exception as exc:
            gap(exc)
            if getattr(exc, "code", None) == 429:
                limited = True

    if not limited:
        for record in cfg.get("deposits", []):
            try:
                add(deposited_report(domain, record, now))
            except Exception as exc:
                gap(exc)
    if domain in ("dgap.org", "aei.org", "bruegel.org") and not any(
            doc["bodyType"] == "pdf" and doc["kind"] == "research"
            and doc["window"] != "repository" for doc in items):
        try:
            from importlib import import_module
            source = {"dgap.org": "ssoar", "aei.org": "eric", "bruegel.org": "econstor"}[domain]
            archive = import_module((".think_" if __package__ else "think_") + source, __package__)
            stored, errors = archive.collect(now, pdf_text)
            for reason, count in errors.items():
                stats["gaps"][reason] = stats["gaps"].get(reason, 0) + count
            for doc in stored:
                if strong_body(doc["text"]):
                    add(dict(doc, domain=domain, updatedAt="", via=source, bodyType="pdf",
                             kind="research", window="repository"))
        except Exception as exc:
            gap(exc)
    if time.monotonic() >= deadline:
        gap(ValueError("time budget"))
    count_items(stats, items)
    return stats, items


def enrich(raw, sources):
    now = datetime.fromisoformat(raw["fetchedAt"])
    leads = {f["name"].removesuffix("（Google News 索引）"): f["articles"] for f in raw["rssFeeds"]}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda c: collect_domain(c, leads.get(c["name"], []), now,
                                                         raw["windowHours"]), sources))
    stats = [s for s, _ in results]
    docs = [doc for _, items in results for doc in items]
    docs.sort(key=lambda d: (d["window"] in IN_WEEK, d["publishedAt"][:10]), reverse=True)
    raw["deepResearch"] = dict(articles=[d for d in docs if d["window"] in (*IN_WEEK, "background")],
                               archive=[d for d in docs if d["window"] == "archive"],
                               repository=[d for d in docs if d["window"] == "repository"],
                               coverage=stats, backgroundDays=LOOKBACK_DAYS, archiveDays=ARCHIVE_DAYS)
    return raw


def summary(raw):
    research = raw["deepResearch"]
    docs = research["articles"]
    week = [a for a in docs if a["window"] in IN_WEEK]
    by_date = sum(d["window"] == "week_date" for d in week)
    recent = len({d["domain"] for d in week})
    missing = [s["name"] for s in research["coverage"]
               if not s["bodies"] and not s.get("archive") and not s.get("repository")]
    return (f'官网正文候选中，过去 {raw["windowHours"]:g} 小时有 {recent} 家 {len(week)} 篇'
            f'（含官方项目和期刊，精确时间 {len(week)-by_date} 篇，按日期 {by_date} 篇）。'
            f'背景 {len(docs)-len(week)} 篇。'
            f'另有往期或月度 {len(research.get("archive", []))} 篇，出版存档 '
            f'{len(research.get("repository", []))} 篇。各渠道去重后来自 '
            f'{len(research["coverage"])-len(missing)} 家。未取得正文 {len(missing)} 家{"、".join(missing)}')


def audit(research):
    """Public source checks only. Emit counts and public reference paths, never private bodies."""
    for s in research["coverage"]:
        print("COVERAGE", json.dumps(s, ensure_ascii=False, separators=(",", ":")))
    for key in ("articles", "archive", "repository"):
        for d in research[key]:
            links = [d["link"]]
            if d.get("pdf") and d["pdf"] != d["link"] and "?" not in d["pdf"]:
                links.append(d["pdf"])
            if any(re.search(r"[\s\\|?#@]|%40|::", link, re.I) for link in links):
                continue
            print("PUBLICATION", d["domain"], d["publishedAt"][:10], d["window"],
                  d["bodyType"], d["kind"], len(d["text"]), d["via"], *links)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True, help="Private think.json")
    parser.add_argument("--url", action="append", default=[], help="Supplemental official article URL")
    parser.add_argument("--report", action="append", nargs=4, default=[],
                        metavar=("PDF", "TITLE", "AUTHOR", "DATE"), help="Verified publisher PDF and metadata")
    args = parser.parse_args()
    raw = json.loads(args.raw.read_text(encoding="utf-8"))
    sources = json.loads(CONFIG.read_text(encoding="utf-8"))
    if not (args.url or args.report):
        enrich(raw, sources)
    else:
        for url, *meta in [[u] for u in args.url] + args.report:
            cfg = next((s for s in sources if article_url(url, s["domain"])), None)
            if not cfg:
                parser.error("Expected an approved first-party article URL")
            now = datetime.fromisoformat(raw["fetchedAt"])
            if meta:
                title, author, stamp = meta
                item = direct_report(cfg["domain"], dict(link=url, title=title, author=author,
                                     publishedAt=stamp), now, raw["windowHours"])
            else:
                item = read_article(cfg["domain"], url, "supplement", "", now, raw["windowHours"], archive=True)
            research = raw["deepResearch"]
            previous = research["articles"] + research.get("archive", []) + research.get("repository", [])
            older = item["window"] == "archive"
            docs = research.setdefault("archive" if older else "articles", [])
            if not any(d["link"] == item["link"] or (item.get("pdf") and d.get("pdf") == item["pdf"])
                       or (item["domain"] == d["domain"] and item["title"] == d["title"]) for d in previous):
                docs.append(dict(item, institution=cfg["name"]))
                stat = next(s for s in raw["deepResearch"]["coverage"] if s["domain"] == cfg["domain"])
                count_items(stat, [a for group in ("articles", "archive", "repository")
                                   for a in research.get(group, []) if a["domain"] == cfg["domain"]])
                stat["tried"] += 1
    args.raw.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    print(summary(raw))
