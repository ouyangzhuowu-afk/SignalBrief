"""Synthetic EconStor records, including issue numbers that look like months."""
import unittest
from datetime import datetime
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from scripts import think_econstor as ec

NOW = datetime(2027, 1, 1)
TITLE = "Investment decisions under uncertainty"
SERIES = list(ec.SERIES.values())


def url(n):
    return ec.HANDLE + str(n)


def listing(*nums):
    return "".join(f'<a href="/handle/10419/{n}">Title</a>' for n in nums)


def record(n, series):
    pdf = f"{ec.BASE}bitstream/10419/{n}/1/12345.pdf"
    return f"""
    <meta name="citation_title" content="{TITLE} {n}">
    <meta name="citation_abstract_html_url" content="{url(n)}">
    <meta name="citation_publisher" content="Brussels: Bruegel">
    <meta name="citation_technical_report_institution" content="{series}">
    <meta name="citation_author" content="Smith, Alice">
    <meta name="citation_publication_date" content="2026">
    <meta name="citation_pdf_url" content="{pdf}">
    <a href="{pdf}">Download</a>"""


def paper(n, series):
    return f"{series} {TITLE} {n}\nIssue n˚12/26 | June 2026\n" + "economic research " * 300


class EconStorTests(unittest.TestCase):
    def test_newest_record_per_series_before_additional_papers_and_rate_limits(self):
        first, second = SERIES
        with patch.object(ec, "_fetch", side_effect=[
                listing(300001, 300002, 300002), listing(300003),
                record(300002, first), b"one", record(300003, second), b"two",
                HTTPError(url(300001), 429, "rate limited", {}, None)]) as fetch:
            arts, gaps = ec.collect(NOW, Mock(side_effect=[paper(300002, first), paper(300003, second)]))
        self.assertEqual([a["link"] for a in arts], [url(300002), url(300003)])
        self.assertEqual(arts[0]["publishedAt"], "2026-06")
        self.assertEqual(arts[1]["author"], "Smith, Alice")
        self.assertEqual(gaps, {"HTTP 429": 1})
        self.assertEqual(fetch.call_count, 7)

    def test_publication_precision(self):
        self.assertEqual(ec._published("2026", "Policy Brief 12/2026", NOW), "2026")
        self.assertEqual(ec._published("2026", "ISSUE 05/2026 | 26 MARCH 2026", NOW), "2026-03-26")
        for bad in ("Issue n˚12/26 | June 2027", "Issue 12/26 | 31 FEBRUARY 2026"):
            with self.assertRaises(ValueError):
                ec._published("2026", bad, NOW)
        with self.assertRaises(ValueError):
            ec._published("2027", "Issue 1/27 | 02 January 2027", NOW)

    def test_one_unavailable_series_does_not_erase_the_other(self):
        with patch.object(ec, "_fetch", side_effect=[
                TimeoutError(), listing(300003), record(300003, SERIES[1]), b"pdf"]):
            arts, gaps = ec.collect(NOW, lambda _: paper(300003, SERIES[1]))
        self.assertEqual([a["link"] for a in arts], [url(300003)])
        self.assertEqual(gaps, {"TimeoutError": 1})

    def test_wrong_collection_publisher_title_or_file(self):
        first, second = SERIES
        good = record(300001, first)
        for bad in (record(300001, second), good.replace("Brussels: Bruegel", "Other"),
                    good.replace("/300001/1/", "/300002/1/"),
                    good.replace("www.econstor.eu/bitstream", "example.org/bitstream"),
                    good.replace(TITLE, "Other research"), record(300002, first)):
            with self.subTest(bad=bad), patch.object(ec, "_fetch", side_effect=[bad, b"pdf"]):
                with self.assertRaises(ValueError):
                    ec._article(url(300001), first, NOW, lambda _: paper(300001, first))

    def test_block_foreign_host_redirect_and_incomplete_text(self):
        with patch.object(ec, "build_opener") as build:
            for suffix in ("?next=2", "/../doc", "#test"):
                with self.assertRaises(ValueError):
                    ec._fetch(url(300001) + suffix)
            with self.assertRaises(ValueError):
                ec._fetch("https://www.econstor.eu.example.org/handle/10419/300001")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            ec._NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.org")
        with patch.object(ec, "_fetch", side_effect=[record(300001, SERIES[0]), b"pdf"]):
            with self.assertRaisesRegex(ValueError, "short PDF"):
                ec._article(url(300001), SERIES[0], NOW, lambda _: paper(300001, SERIES[0])[:400])
