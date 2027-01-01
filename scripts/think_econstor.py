"""Read archived Bruegel papers from the publisher's two EconStor collections."""
import re
import subprocess
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://www.econstor.eu/"
HANDLE = BASE + "handle/10419/"
SERIES = {HANDLE + "77970": "Bruegel Working Paper", HANDLE + "45499": "Bruegel Policy Brief"}
ITEM = re.compile(re.escape(HANDLE) + r"([1-9][0-9]{5,7})")
PDF = re.compile(re.escape(BASE) + r"bitstream/10419/([1-9][0-9]{5,7})/1/[0-9]+[xX]?\.pdf")
MONTHS = "january february march april may june july august september october november december".split()


class _Gap(ValueError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise _Gap("redirect")


def _fetch(url):
    pdf = PDF.fullmatch(url)
    if not pdf and url not in SERIES and not ITEM.fullmatch(url):
        raise _Gap("invalid EconStor URL")
    req = Request(url, headers={"User-Agent": "SignalBrief/1.0 public research reader"})
    limit = 10_000_000 if pdf else 500_000
    with build_opener(_NoRedirect()).open(req, timeout=5) as r:
        if r.geturl() != url or r.headers.get_content_type() != ("application/pdf" if pdf else "text/html"):
            raise _Gap("unexpected response")
        data = r.read(limit + 1)
    if len(data) > limit or (pdf and not data.startswith(b"%PDF-")):
        raise _Gap("oversize or invalid download")
    return data if pdf else data.decode("utf-8", "replace")


class _Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.meta = defaultdict(list)
        self.links = {}
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("name") and a.get("content"):
            self.meta[a["name"].lower()].append(a["content"].strip())
        if tag == "a" and a.get("href"):
            self.links[urljoin(BASE, a["href"])] = None

    def one(self, field):
        values = self.meta["citation_" + field]
        if len(values) != 1 or not values[0]:
            raise _Gap("missing or ambiguous metadata")
        return values[0]


def _published(year, text, now):
    # 12/2026 is the paper number, not a calendar date. Use only a dated issue line.
    if not re.fullmatch(r"20[0-9]{2}", year) or int(year) > now.year:
        raise _Gap("invalid year")
    header = re.search(r"issue\s*(?:n[˚º°o.]*)?\s*\d{1,3}/(\d{2,4})\s*\|\s*"
                       r"(?:(\d{1,2})\s+)?([a-z]+)\s+(20\d\d)\b", text[:16000], re.I)
    if not header or header[3].lower() not in MONTHS:
        return year
    month = MONTHS.index(header[3].lower()) + 1
    if header[4] != year or header[1] not in (year, year[-2:]):
        raise _Gap("conflicting issue date")
    if (int(year), month) > (now.year, now.month):
        raise _Gap("future issue")
    if not header[2]:
        return f"{year}-{month:02d}"
    stamp = date(int(year), month, int(header[2]))
    if stamp > now.date():
        raise _Gap("future issue")
    return stamp.isoformat()


def _key(value):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", value.casefold()))


def _article(url, series, now, pdf_text):
    page = _Page(_fetch(url))
    if (page.one("publisher") != "Brussels: Bruegel" or
            page.one("technical_report_institution") != series or
            page.one("abstract_html_url") != url):
        raise _Gap("wrong institution or record")
    title, authors = page.one("title"), page.meta["citation_author"]
    if not authors or not all(authors) or len(_key(title)) < 12:
        raise _Gap("invalid author or title")
    pdf, year = page.one("pdf_url"), page.one("publication_date")
    match = PDF.fullmatch(pdf)
    if not match or match[1] != ITEM.fullmatch(url)[1] or pdf not in page.links:
        raise _Gap("mismatched PDF")
    _published(year, "", now)
    text = pdf_text(_fetch(pdf)).strip()
    cover = _key(text[:2200])
    if _key(title) not in cover or _key(series) not in cover:
        raise _Gap("PDF title or series mismatch")
    if len(" ".join(text.split())) < 4000:
        raise _Gap("short PDF")
    return dict(title=title, author=" / ".join(authors), text=text, link=url,
                pdf=pdf, publishedAt=_published(year, text, now))


def collect(now, pdf_text):
    """Read at most four archival PDFs. Never treat repository order as publication date."""
    items, gaps = {}, Counter()
    deadline = time.monotonic() + 26
    candidates = []
    for index, series in SERIES.items():
        try:
            listing = _Page(_fetch(index))
            # The page is grouped by year, not by issue. Prefer the most recent deposits.
            ids = sorted((int(m[1]) for u in listing.links if (m := ITEM.fullmatch(u))), reverse=True)
            if not ids:
                gaps["no records"] += 1
            candidates.extend((i, HANDLE + str(n), series) for i, n in enumerate(ids[:2]))
        except HTTPError as exc:
            gaps[f"HTTP {exc.code}"] += 1
            if exc.code in (401, 403, 429, 503):
                return [], dict(gaps)
        except (OSError, HTTPException, ValueError) as exc:
            gaps[str(exc) if isinstance(exc, _Gap) else type(exc).__name__] += 1

    for _, url, series in sorted(candidates):
        if time.monotonic() >= deadline:
            gaps["time budget"] += 1
            break
        try:
            item = _article(url, series, now, pdf_text)
            items.setdefault(_key(item["title"]), item)
        except HTTPError as exc:
            gaps[f"HTTP {exc.code}"] += 1
            if exc.code in (401, 403, 429, 503):
                break
        except (OSError, HTTPException, ValueError, subprocess.SubprocessError) as exc:
            gaps[str(exc) if isinstance(exc, _Gap) else type(exc).__name__] += 1
    return sorted(items.values(), key=lambda a: a["publishedAt"], reverse=True), dict(gaps)
