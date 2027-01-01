"""Offline tests for matching ERIC metadata with published reports."""
import json
import unittest
from datetime import datetime
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from scripts import think_eric as eric

NOW = datetime(2027, 1, 1)
TITLE = "Comparing student attendance across districts"


def row(n, issued="2026-06-00"):
    return dict(id=f"ED{n:06}", title=f"{TITLE} {n}", author=["Jo Smith", "Ana Bell"],
                publisher=eric.INSTITUTE + ". Washington DC", source=eric.INSTITUTE,
                institution=[eric.INSTITUTE + " (AEI)"], publicationdateyear=int(issued[:4]),
                publicationdate=issued)


def catalog(*rows):
    return json.dumps({"response": {"docs": rows}}).encode()


def body(n):
    return (eric.INSTITUTE.upper() + "\n" + "School attendance by region. " * 90 +
            f"\n{TITLE} {n}\nJo Smith and Ana Bell\n" + "Data and methodology. " * 100)


class EricArchiveTests(unittest.TestCase):
    def test_date_precision_order_and_deduplication(self):
        page = catalog(row(1, "2026-00-00"), row(2), row(3, "2026-06-21"), row(2))
        with patch.object(eric, "_fetch", side_effect=[page, b"p3", b"p2", b"p1"]) as fetch:
            items, gaps = eric.collect(NOW, Mock(side_effect=[body(3), body(2), body(1)]))
        self.assertEqual(gaps, {})
        self.assertEqual([a["publishedAt"] for a in items], ["2026-06-21", "2026-06", "2026"])
        self.assertEqual(items[0]["link"], "https://files.eric.ed.gov/fulltext/ED000003.pdf")
        self.assertEqual(items[0]["pdf"], items[0]["link"])
        self.assertEqual(items[0]["author"], "Jo Smith / Ana Bell")
        self.assertEqual(fetch.call_count, 4)

    def test_catalog_cannot_inject_downloads_or_misattribute_publishers(self):
        bad = [dict(row(1), **{k: v}) for k, v in [
            ("id", "../ED000001"), ("source", "Other Institute"),
            ("publisher", eric.INSTITUTE + " Unrelated Organization"),
            ("institution", ["Other Institute"]), ("author", []), ("title", ""),
            ("publicationdateyear", 2025), ("publicationdate", "2026-00-12"),
            ("publicationdate", "2026-02-29"), ("publicationdate", "2027-01-02")]]
        with patch.object(eric, "_fetch", return_value=catalog(*bad, row(2, "2027-01-02"), None)) as fetch:
            items, gaps = eric.collect(NOW, None)
        self.assertEqual(items, [])
        self.assertEqual(sum(gaps.values()), len(bad) + 2)
        fetch.assert_called_once_with(eric._index(NOW.year), NOW.year)

    def test_pdf_requires_title_publisher_author_and_body(self):
        # Six IDs with identical publication months. Only the five highest are tried.
        texts = [body(6).replace(TITLE, "Other title"), body(5).replace(eric.INSTITUTE.upper(), ""),
                 body(4).replace("Ana Bell", "Editor"), "Summary", body(2)]
        page = catalog(*(row(i) for i in range(1, 7)))
        with patch.object(eric, "_fetch", side_effect=[page] + [b"pdf"] * 5):
            items, gaps = eric.collect(NOW, Mock(side_effect=texts))
        self.assertEqual([a["title"] for a in items], [TITLE + " 2"])
        self.assertEqual(gaps, {"PDF title or publisher mismatch": 2,
                                "PDF author mismatch": 1, "short PDF": 1})

    def test_bounds_and_rate_limit(self):
        page = catalog(*(row(i) for i in range(1, 8)))
        for code in (401, 403, 429, 503):
            failure = HTTPError(eric.FILES, code, "denied", {}, None)
            with self.subTest(code=code), patch.object(
                    eric, "_fetch", side_effect=[page, b"one", failure]):
                items, gaps = eric.collect(NOW, Mock(return_value=body(7)))
                self.assertEqual(len(items), 1)
                self.assertEqual(gaps, {f"HTTP {code}": 1})
        with patch.object(eric, "_fetch", side_effect=[page, b"a", b"b", b"c"]):
            items, gaps = eric.collect(NOW, Mock(side_effect=[body(7), body(6), body(5)]))
            self.assertEqual(len(items), 3)
            self.assertEqual(gaps, {})

    def test_network_constraints(self):
        for url in (eric.FILES + "ED000001.pdf?next=evil", eric.FILES + "../../ED000001.pdf",
                    "https://files.eric.ed.gov.example.org/fulltext/ED000001.pdf",
                    eric._index(NOW.year) + "&extra=1"):
            with self.assertRaises(ValueError):
                eric._fetch(url, NOW.year)
        with self.assertRaises(ValueError):
            eric._NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.org")
        with patch.object(eric, "build_opener") as build:
            url = eric.FILES + "ED000001.pdf"
            response = build.return_value.open.return_value.__enter__.return_value
            response.geturl.return_value = url
            response.headers.get_content_type.return_value = "application/pdf"
            response.read.return_value = b"<html>no paper</html>"
            with self.assertRaises(ValueError):
                eric._fetch(url, NOW.year)
