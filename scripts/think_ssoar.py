"""DGAP's public SSOAR archive. Keep archival dates separate from the news window."""
import re
import subprocess
import time
import unicodedata
from collections import Counter, defaultdict
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote_plus, urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://www.ssoar.info/ssoar/"
INSTITUTE = "Forschungsinstitut der Deutschen Gesellschaft für Auswärtige Politik e.V."
# Most issued dates have only a year. Search the newest deposits, then sort by issue.
INDEX = (BASE + "discover?query=DGAP&sort_by=dc.date.accessioned_dt&order=desc"
         "&filtertype=institution&filter_relational_operator=equals&filter=" + quote_plus(INSTITUTE))
HANDLE = re.compile(re.escape(BASE) + r"handle/document/([1-9][0-9]{0,8})")
PDF = re.compile(re.escape(BASE) + r"bitstream/document/([1-9][0-9]{0,8})/1/"
                 r"(ssoar-[a-zA-Z0-9_-]+\.pdf)")
DOWNLOAD = re.compile(re.escape(BASE) + r"bitstream/handle/document/[1-9][0-9]{0,8}/"
                      r"(ssoar-[a-zA-Z0-9_-]+\.pdf)\?sequence=1&isAllowed=y&lnkname=\1")
MONTHS = ("january januar", "february februar", "march märz maerz", "april", "may mai",
          "june juni", "july juli", "august", "september", "october oktober",
          "november", "december dezember")


class _Blocked(ValueError):
    """A short internal label safe for public counters."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise _Blocked("redirect")


def _fetch(url, *, pdf=False):
    allowed = DOWNLOAD.fullmatch(url) if pdf else url == INDEX or HANDLE.fullmatch(url)
    if not allowed:
        raise _Blocked("outside SSOAR archive")
    req = Request(url, headers={"User-Agent": "SignalBrief/1.0 (public research reader)"})
    limit = 8_000_000 if pdf else 750_000
    with build_opener(_NoRedirect()).open(req, timeout=4) as r:
        if r.geturl() != url or r.headers.get_content_type() != ("application/pdf" if pdf else "text/html"):
            raise _Blocked("unexpected response")
        data = r.read(limit + 1)
    if len(data) > limit:
        raise _Blocked("oversize")
    if pdf and not data.startswith(b"%PDF-"):
        raise _Blocked("invalid PDF")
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
            self.meta[a["name"].lower()].append(a["content"].replace("\xad", "").strip())
        if tag == "a" and a.get("href"):
            self.links[urljoin(BASE, a["href"])] = None

    def one(self, field):
        vals = self.meta[field]
        if len(vals) != 1 or not vals[0]:
            raise _Blocked("missing or ambiguous metadata")
        return vals[0]


def _issue(year, text, now):
    # A repository accession timestamp or a date inside a reference is not publication.
    if not re.fullmatch(r"20\d\d", year) or int(year) > now.year:
        raise _Blocked("invalid year")
    for month, y in re.findall(r"(?:No|Nr)\.\s*\d+\s*\|?\s*([a-zä]+)\s+(20\d\d)",
                               text[:6500], re.I):
        for i, names in enumerate(MONTHS, 1):
            if month.casefold() in names.split():
                if y != year or (int(y), i) > (now.year, now.month):
                    raise _Blocked("conflicting or future date")
                return f"{year}-{i:02}"
    return year


def _key(value):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", value.casefold()))


def _article(url, page, now, pdf_text):
    if (INSTITUTE not in page.meta["dc.contributor"] or
            not any(s.startswith("DGAP ") for s in page.meta["dc.source"])):
        raise _Blocked("wrong institution")
    if page.one("citation_abstract_html_url") != url:
        raise _Blocked("wrong handle")
    title = page.one("citation_title")
    authors = page.meta["citation_author"]
    if not authors or not all(authors) or len(_key(title)) < 12 or _key(title) != _key(page.one("dc.title")):
        raise _Blocked("invalid title or author")

    match = PDF.fullmatch(page.one("citation_pdf_url"))
    if not match or match[1] != HANDLE.fullmatch(url)[1]:
        raise _Blocked("invalid PDF reference")
    ident, name = match.groups()
    # Use the public direct link, never a redirect containing a temporary session ID.
    pdf = f"{BASE}bitstream/handle/document/{ident}/{name}?sequence=1&isAllowed=y&lnkname={name}"
    if pdf not in page.links:
        raise _Blocked("missing PDF link")
    year = page.one("citation_date")
    _issue(year, "", now)
    if any(y[:4] != year for y in page.meta["dcterms.issued"]):
        raise _Blocked("conflicting issue year")
    text = pdf_text(_fetch(pdf, pdf=True)).strip()
    if _key(title) not in _key(text[:1800]) or "DGAP" not in text[:1800]:
        raise _Blocked("PDF title or series mismatch")
    if len(" ".join(text.split())) < 3000:
        raise _Blocked("short PDF")
    return dict(title=title, author=" / ".join(authors), text=text, link=url, pdf=pdf,
                publishedAt=_issue(year, text, now))


def collect(now, pdf_text):
    """Bound serial requests. Stop on rate limits and never return a catalog-only hit."""
    gaps, items = Counter(), {}
    deadline = time.monotonic() + 18
    try:
        listing = _Page(_fetch(INDEX))
        urls = [link for link in listing.links if HANDLE.fullmatch(link)]
        if not urls:
            raise _Blocked("no records")
        for url in urls[:5]:
            if len(items) == 3:
                break
            if time.monotonic() >= deadline:
                gaps["time budget"] += 1
                break
            try:
                item = _article(url, _Page(_fetch(url)), now, pdf_text)
                items.setdefault(_key(item["title"]), item)
            except HTTPError as exc:
                if exc.code in (401, 403, 429, 503):
                    raise
                gaps[f"HTTP {exc.code}"] += 1
            except _Blocked as exc:
                gaps[str(exc)] += 1
            except (OSError, HTTPException, ValueError, subprocess.SubprocessError) as exc:
                gaps[type(exc).__name__] += 1
    except HTTPError as exc:
        gaps[f"HTTP {exc.code}"] += 1
    except _Blocked as exc:
        gaps[str(exc)] += 1
    except (OSError, HTTPException, ValueError) as exc:
        gaps[type(exc).__name__] += 1
    return sorted(items.values(), key=lambda a: a["publishedAt"], reverse=True), dict(gaps)
