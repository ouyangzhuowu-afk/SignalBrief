"""Offline checks for DGAP's SSOAR archive."""
import unittest
from datetime import datetime
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from scripts import think_ssoar as archive

NOW = datetime(2027, 1, 1)
TITLE = "Research cooperation and economic development"
BASE = archive.BASE


def handle(n):
    return f"{BASE}handle/document/{n}"


def page(n, year="2026"):
    file = f"ssoar-{year}-sample_{n}.pdf"
    return f"""
    <meta name="DC.contributor" content="{archive.INSTITUTE}">
    <meta name="DC.source" content="DGAP Policy Brief">
    <meta name="DC.title" content="{TITLE} {n}">
    <meta name="citation_title" content="{TITLE} {n}">
    <meta content="Smith, Alex" name="citation_author">
    <meta name="citation_date" content="{year}">
    <meta name="DCTERMS.dateAccepted" content="2026-11-23">
    <meta name="citation_abstract_html_url" content="{handle(n)}">
    <meta name="citation_pdf_url" content="{BASE}bitstream/document/{n}/1/{file}">
    <a href="{BASE}bitstream/handle/document/{n}/{file}?sequence=1&amp;isAllowed=y&amp;lnkname={file}">PDF</a>"""


def body(n, label="Nr. 3 | März 2026"):
    return f"DGAP Policy Brief\n{TITLE} {n}\n{label}\n" + "The analysis examines a test case. " * 100


def listing(*numbers):
    return "".join(f'<a href="{handle(n)}">Report</a>' for n in numbers)


class ArchiveTests(unittest.TestCase):
    def test_sorted_by_cover_not_accession_with_uncertain_year_last(self):
        with patch.object(archive, "_fetch", side_effect=[
                listing(11, 11, 12, 13), page(11), b"pdf", page(12), b"pdf", page(13), b"pdf"]):
            arts, gaps = archive.collect(NOW, Mock(side_effect=[
                body(11), body(12, "June 2026 was a separate event"), body(13, "No. 11\nAugust 2026")]))
        self.assertEqual(gaps, {})
        self.assertEqual([a["publishedAt"] for a in arts], ["2026-08", "2026-03", "2026"])
        self.assertEqual(arts[0]["link"], handle(13))
        self.assertNotIn("jsessionid", arts[0]["pdf"])
        self.assertEqual(arts[1]["author"], "Smith, Alex")

    def test_outside_hosts_and_redirects_rejected(self):
        urls = [handle(1).replace("www.ssoar.info", h) for h in (
            "www.ssoar.info.example.org", "www.ssoar.info@example.org", "ssoar.info")]
        urls += [handle(1) + suffix for suffix in ("/../../other", "?x=2", "%2F")]
        html = "".join(f'<a href="{url}">Report</a>' for url in urls)
        with patch.object(archive, "_fetch", return_value=html) as fetch:
            self.assertEqual(archive.collect(NOW, None), ([], {"no records": 1}))
            fetch.assert_called_once_with(archive.INDEX)
        with self.assertRaises(ValueError):
            archive._NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.org")

    def test_wrong_institution_title_handle_or_download_cannot_reach_pdf(self):
        for bad in (page(1).replace(archive.INSTITUTE, "Another institution"),
                    page(1).replace("DGAP Policy Brief", "Unknown series"),
                    page(1).replace(TITLE, "Another title", 1), page(2),
                    page(1).replace("/document/1/1/", "/document/2/1/"),
                    page(1).replace("www.ssoar.info/ssoar/bitstream", "example.org/ssoar/bitstream"),
                    page(1).replace("?sequence=1", "?sequence=2"), page(1, "2028")):
            with self.subTest(bad=bad), patch.object(archive, "_fetch", side_effect=[listing(1), bad]):
                items, gaps = archive.collect(NOW, None)
                self.assertFalse(items)
                self.assertEqual(sum(gaps.values()), 1)

    def test_block_title_mismatch_short_pdf_and_future_or_inconsistent_months(self):
        for text in (body(2), body(1)[:490], body(1, "No. 2 January 2025"), body(1, "No. 4 April 2027")):
            with self.subTest(text=text[:80]), patch.object(
                    archive, "_fetch", side_effect=[listing(1), page(1), b"pdf"]):
                items, gaps = archive.collect(NOW, lambda _: text)
                self.assertFalse(items)
                self.assertEqual(sum(gaps.values()), 1)

    def test_rate_limit_stops_more_requests_preserving_verified_records(self):
        err = HTTPError(handle(2), 429, "rate limited", {}, None)
        with patch.object(archive, "_fetch", side_effect=[listing(1, 2, 3), page(1), b"pdf", err]) as fetch:
            items, gaps = archive.collect(NOW, lambda _: body(1))
        self.assertEqual(len(items), 1)
        self.assertEqual(gaps, {"HTTP 429": 1})
        self.assertEqual(fetch.call_count, 4)

    def test_time_budget_does_not_start_another_request(self):
        with patch.object(archive.time, "monotonic", side_effect=[100, 104, 122]), \
                patch.object(archive, "_fetch", side_effect=[listing(1, 2), page(1), b"pdf"]):
            items, gaps = archive.collect(NOW, lambda _: body(1))
        self.assertEqual([a["link"] for a in items], [handle(1)])
        self.assertEqual(gaps, {"time budget": 1})

    def test_bad_or_missing_pdf_reader_is_not_a_full_text_hit(self):
        with patch.object(archive, "_fetch", side_effect=[listing(1), page(1), b"pdf"]):
            items, gaps = archive.collect(NOW, Mock(side_effect=ValueError("unavailable")))
        self.assertFalse(items)
        self.assertEqual(gaps, {"ValueError": 1})

    def test_rejects_html_masquerading_as_pdf_and_oversize(self):
        url = BASE + "bitstream/handle/document/1/ssoar-1.pdf?sequence=1&isAllowed=y&lnkname=ssoar-1.pdf"
        with patch.object(archive, "build_opener") as builder:
            for bad in (url.replace("www.ssoar.info", "example.org"), handle(1),
                        url + "&next=1", url.replace("lnkname=ssoar-1", "lnkname=ssoar-2")):
                with self.assertRaisesRegex(ValueError, "outside SSOAR"):
                    archive._fetch(bad, pdf=True)
            builder.assert_not_called()
            response = builder.return_value.open.return_value.__enter__.return_value
            response.geturl.return_value = url
            response.headers.get_content_type.return_value = "application/pdf"
            for reason, data in (("invalid PDF", b"<html>verification</html>"),
                                 ("oversize", b"%PDF-" + b"x" * 8_000_000)):
                response.read.return_value = data
                with self.assertRaisesRegex(ValueError, reason):
                    archive._fetch(url, pdf=True)
