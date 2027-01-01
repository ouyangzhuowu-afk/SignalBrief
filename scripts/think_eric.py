"""AEI reports in the US Department of Education's ERIC archive."""
import json
import re
import subprocess
import time
import unicodedata
from collections import Counter
from datetime import date
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

INSTITUTE = "American Enterprise Institute"
FILES = "https://files.eric.ed.gov/fulltext/"
PDF = re.compile(re.escape(FILES) + r"ED[0-9]{6,7}\.pdf")


def _index(year):
    return "https://api.ies.ed.gov/eric/?" + urlencode({
        "search": f'source:"{INSTITUTE}" AND publicationdateyear:[{year-1} TO {year}]',
        "format": "json", "rows": 100,
        "fields": "id,title,author,source,publisher,institution,publicationdateyear,publicationdate",
    })


class _Blocked(ValueError):
    """Safe diagnostic labels."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise _Blocked("redirect")


def _fetch(url, year):
    pdf = bool(PDF.fullmatch(url))
    if not pdf and url != _index(year):
        raise _Blocked("outside ERIC archive")
    limit = 8_000_000 if pdf else 450_000
    req = Request(url, headers={"User-Agent": "SignalBrief/1.0 (public research reader)"})
    with build_opener(_NoRedirect()).open(req, timeout=5) as response:
        # ERIC's JSON service is currently served as text/plain.
        allowed = {"application/pdf"} if pdf else {"application/json", "text/plain"}
        if response.geturl() != url or response.headers.get_content_type() not in allowed:
            raise _Blocked("unexpected response")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise _Blocked("oversize")
    if pdf and not data.startswith(b"%PDF-"):
        raise _Blocked("invalid PDF")
    return data


def _key(value):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", value.casefold()))


def _record(row, now):
    if not isinstance(row, dict) or not re.fullmatch(r"ED[0-9]{6,7}", str(row.get("id"))):
        raise _Blocked("invalid ERIC ID")
    if (row.get("source") != INSTITUTE or
            not str(row.get("publisher")).startswith(INSTITUTE + ". ") or
            not isinstance(row.get("institution"), list) or
            INSTITUTE + " (AEI)" not in row["institution"]):
        raise _Blocked("wrong institution")
    title, authors = row.get("title"), row.get("author")
    if (not isinstance(title, str) or len(_key(title)) < 12 or not isinstance(authors, list)
            or not authors or not all(isinstance(a, str) and _key(a) for a in authors)):
        raise _Blocked("invalid title or author")
    raw = str(row.get("publicationdate"))
    if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", raw):
        raise _Blocked("invalid date")
    year, month, day = map(int, raw.split("-"))
    if (year != row.get("publicationdateyear") or year not in (now.year - 1, now.year)
            or (not month and day) or (year, month, day) > (now.year, now.month, now.day)):
        raise _Blocked("conflicting or future date")
    # Zeroes denote unavailable precision, never January or day one.
    date(year, month or 1, day or 1)
    issued = raw if day else raw[:7] if month else raw[:4]
    link = FILES + row["id"] + ".pdf"
    return dict(title=title, author=" / ".join(authors), link=link, pdf=link, publishedAt=issued)


def _article(item, now, pdf_text):
    text = pdf_text(_fetch(item["pdf"], now.year))
    if not isinstance(text, str) or len(" ".join(text.split())) < 3000:
        raise _Blocked("short PDF")
    # Two-column reports may encode the byline after the entire first page.
    head = _key(text[:6000])
    if _key(INSTITUTE) not in head or _key(item["title"]) not in head:
        raise _Blocked("PDF title or publisher mismatch")
    if any(_key(a) not in head for a in item["author"].split(" / ")):
        raise _Blocked("PDF author mismatch")
    return dict(item, text=text.strip())


def collect(now, pdf_text):
    """Newest verified records from two calendar years. Never return abstract-only rows."""
    deadline = time.monotonic() + 20
    gaps, candidates, results = Counter(), {}, {}
    try:
        data = json.loads(_fetch(_index(now.year), now.year))
        response = data.get("response") if isinstance(data, dict) else None
        rows = response.get("docs") if isinstance(response, dict) else None
        if not isinstance(rows, list) or not rows:
            raise _Blocked("no records")
        for row in rows[:100]:
            try:
                item = _record(row, now)
                candidates[item["pdf"]] = item
            except _Blocked as e:
                gaps[str(e)] += 1
            except ValueError:
                gaps["invalid date"] += 1
        ordered = sorted(candidates.values(), key=lambda x: (x["publishedAt"], x["link"]), reverse=True)
        for item in ordered[:5]:
            if len(results) >= 3:
                break
            if time.monotonic() >= deadline:
                gaps["time budget"] += 1
                break
            try:
                article = _article(item, now, pdf_text)
                results.setdefault(_key(item["title"]), article)
            except HTTPError as e:
                if e.code in (401, 403, 429, 503):
                    raise
                gaps[f"HTTP {e.code}"] += 1
            except _Blocked as e:
                gaps[str(e)] += 1
            except (OSError, HTTPException, ValueError, subprocess.SubprocessError) as e:
                gaps[type(e).__name__] += 1
    except HTTPError as e:
        gaps[f"HTTP {e.code}"] += 1
    except _Blocked as e:
        gaps[str(e)] += 1
    except (OSError, HTTPException, ValueError) as e:
        gaps[type(e).__name__] += 1
    return list(results.values()), dict(gaps)
