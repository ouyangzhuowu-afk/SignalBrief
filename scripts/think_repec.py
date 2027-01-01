"""Find CGD papers in IDEAS. The caller still verifies each first-party PDF."""
import re
from datetime import date
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

_BASE = "https://ideas.repec.org"
_LIMIT = 300_000
_PER_SERIES = 2
_PDF = re.compile(r"https://www\.cgdev\.org/sites/default/files/(?:[A-Za-z0-9_.(),-]|%20)+\.pdf")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read(url):
    # Only IDEAS series pages and numeric publication IDs are constructed below.
    req = Request(url, headers={"User-Agent": "SignalBrief/1.0 public research reader"})
    with build_opener(_NoRedirect).open(req, timeout=6) as response:
        if response.geturl() != url or response.headers.get_content_type() != "text/html":
            raise ValueError("Unexpected catalog response")
        data = response.read(_LIMIT + 1)
        if len(data) > _LIMIT:
            raise ValueError("Catalog response too large")
        return data.decode("utf-8")


class _Catalog(HTMLParser):
    def __init__(self, series):
        super().__init__()
        self.series = series
        self.in_list = False
        self.ids = []
        self.meta = {}
        self.pdf = ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "ul":
            # The links for 'By downloads' and 'By citations' precede this list.
            self.in_list = "paperlist" in a.get("class", "").split()
        elif tag == "a" and self.in_list and len(self.ids) < _PER_SERIES:
            match = re.fullmatch(rf"/p/cgd/{self.series}/([0-9]{{1,7}})\.html", a.get("href", ""))
            if match and match[1] not in self.ids:
                self.ids.append(match[1])
        elif tag == "meta":
            self.meta[a.get("name", "").lower()] = " ".join(a.get("content", "").split())
        elif tag == "input" and a.get("name") == "url" and _PDF.fullmatch(a.get("value", "")):
            self.pdf = a["value"]

    def handle_endtag(self, tag):
        if tag == "ul":
            self.in_list = False

    def entry(self, number, url):
        m = self.meta
        title = m.get("citation_title")
        author = m.get("citation_authors") or m.get("author")
        published = m.get("citation_publication_date", "").replace("/", "-")
        if (not self.pdf or not title or not author or
                m.get("citation_publisher") != "Center for Global Development" or
                m.get("citation_technical_report_number") != number or
                m.get("citation_abstract_html_url", url) != url or
                not re.fullmatch(r"[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?", published)):
            return None
        # Calendar validation only. A missing day stays missing.
        date.fromisoformat(published + "-01" if len(published) == 7 else published)
        return dict(title=title, author=author, link=self.pdf, publishedAt=published, catalog=url)


def _page(series, url):
    parser = _Catalog(series)
    parser.feed(_read(url))
    parser.close()
    return parser


def discover() -> list[dict]:
    """Read at most six small pages. No downloads, retries or inferred URLs for PDFs."""
    items = {}
    for series in ("ppaper", "wpaper"):
        try:
            index = _page(series, f"{_BASE}/s/cgd/{series}.html")
        except (OSError, HTTPException, ValueError) as exc:
            if isinstance(exc, HTTPError) and exc.code in (403, 429):
                break
            continue
        for number in index.ids:
            url = f"{_BASE}/p/cgd/{series}/{number}.html"
            try:
                item = _page(series, url).entry(number, url)
            except (OSError, HTTPException, ValueError) as exc:
                if isinstance(exc, HTTPError) and exc.code in (403, 429):
                    return list(items.values())
                continue
            if item:
                items.setdefault(item["link"], item)
    return list(items.values())
