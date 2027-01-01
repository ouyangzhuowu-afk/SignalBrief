"""Offline fixtures for the IDEAS listing and report metadata."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import think_repec as repec


BASE = "https://ideas.repec.org"
FILES = "https://www.cgdev.org/sites/default/files/"


def index(series):
    return (f'<a href="/p/cgd/{series}/1.html">Popular</a>'
            '<ul class="list-unstyled paperlist">'
            f'<a href="//example.org/p/cgd/{series}/8.html"></a>'
            '<a href="/p/cgd/other/7.html"></a>' +
            ''.join(f'<a href="/p/cgd/{series}/{n}.html"></a>' for n in (6, 6, 5, 4)) +
            '</ul>')


def report(number="6", published="2026/12/02", link=FILES + "Test%20paper.pdf"):
    return f"""
        <meta name="date" content="2027/01/01">
        <META NAME="citation_publisher" CONTENT="Center for Global Development">
        <meta name="citation_title" content="Trade &amp; finance">
        <meta name="citation_authors" content="Ana; Ben">
        <meta name="citation_technical_report_number" content="{number}">
        <meta name="citation_publication_date" content="{published}">
        <INPUT TYPE="radio" NAME="url" VALUE="{link}">"""


class RepecTests(unittest.TestCase):
    def test_recent_list_only_bounded_deduplicated_and_date_precision(self):
        with patch.object(repec, "_read", side_effect=[
            index("ppaper"), report(), report("5"), index("wpaper"),
            report(published="2026/11", link=FILES + "w.pdf"), report("5", "2026/02/29")
        ]) as read:
            items = repec.discover()
        self.assertEqual([call.args[0] for call in read.call_args_list], [
            url for series in ("ppaper", "wpaper") for url in (
                f"{BASE}/s/cgd/{series}.html", f"{BASE}/p/cgd/{series}/6.html",
                f"{BASE}/p/cgd/{series}/5.html")])
        self.assertEqual(items, [
            dict(title="Trade & finance", author="Ana; Ben", link=FILES + "Test%20paper.pdf",
                 catalog=BASE + "/p/cgd/ppaper/6.html", publishedAt="2026-12-02"),
            dict(title="Trade & finance", author="Ana; Ben", link=FILES + "w.pdf",
                 catalog=BASE + "/p/cgd/wpaper/6.html", publishedAt="2026-11")])

    def test_reject_unverified_metadata_and_nonpublisher_downloads(self):
        bad = [report("55"), report().replace("Center for Global Development", "Other"),
               report(published="2026"), report(published="2026/13"),
               report() + '<meta name="citation_abstract_html_url" content="https://example.org">']
        for url in (FILES + "../x.pdf", FILES + "a.pdf?next=elsewhere", FILES + "x%2fy.pdf",
                    FILES.replace("https:", "http:") + "x.pdf",
                    FILES.replace(".org/", ".org.evil.example/") + "x.pdf"):
            bad.append(report(link=url))
        for html in bad:
            with self.subTest(html=html), patch.object(
                    repec, "_read", side_effect=[index("ppaper"), html, "", ""]):
                self.assertEqual(repec.discover(), [])

    def test_one_failed_series_and_report_do_not_poison_siblings(self):
        with patch.object(repec, "_read", side_effect=[
                TimeoutError(), index("wpaper"), ValueError(), report("5")]):
            self.assertEqual(repec.discover()[0]["catalog"], BASE + "/p/cgd/wpaper/5.html")

    def test_denial_stops_all_remaining_requests(self):
        for code in (403, 429):
            denied = HTTPError(BASE, code, "Denied", {}, None)
            with self.subTest(code=code), patch.object(
                    repec, "_read", side_effect=[index("ppaper"), report(), denied]):
                self.assertEqual(len(repec.discover()), 1)

    def test_oversized_or_redirected_body_is_rejected(self):
        with patch.object(repec, "build_opener") as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.geturl.return_value = BASE
            response.headers.get_content_type.return_value = "text/html"
            response.read.return_value = b"x" * (repec._LIMIT + 1)
            with self.assertRaises(ValueError):
                repec._read(BASE)
            response.read.assert_called_once_with(repec._LIMIT + 1)
            response.geturl.return_value = "https://example.org"
            with self.assertRaises(ValueError):
                repec._read(BASE)
            self.assertEqual(response.read.call_count, 1)
