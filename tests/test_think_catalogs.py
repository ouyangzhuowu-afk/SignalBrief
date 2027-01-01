"""Offline controls for institutional catalogs, archives and document attribution."""
import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import think_research as r
from scripts import think_text


NOW = datetime.fromisoformat("2027-01-01T15:00:00+08:00")
LINK = "https://www.brookings.edu/articles/new-study/"
BODY = "<p>" + "Evidence from a national panel. " * 28 + "</p>"


class CatalogTests(unittest.TestCase):
    def test_blocked_home_still_reads_catalog_and_isolates_old_content(self):
        cfg = dict(domain="brookings.edu", name="Test", catalogs=["/papers/"])
        raw = dict(fetchedAt=NOW.isoformat(), windowHours=24, rssFeeds=[])
        page = '<h1>Panel study</h1><time>2026-11-19</time><article>' + BODY + BODY.replace("panel", "study") + "</article>"
        with patch.object(r, "fetch", side_effect=[HTTPError(LINK, 403, "", {}, None),
                          (LINK, f'<a href="{LINK}">study</a>'), (LINK, page)]):
            result = r.enrich(raw, [cfg])["deepResearch"]
        self.assertEqual(result["articles"], [])
        self.assertEqual(len(result["archive"]), 1)
        self.assertEqual(result["coverage"][0]["bodies"], 0)
        with redirect_stdout(io.StringIO()) as out:
            r.audit(result)
        self.assertNotIn("Evidence from", out.getvalue())
        self.assertIn("PUBLICATION", out.getvalue())

    def test_precision_and_archive_boundaries(self):
        self.assertEqual(r.classify("2026-12-18", NOW, 24, archive=True), "background")
        self.assertEqual(r.classify("2026-12-17", NOW, 24, archive=True), "archive")
        self.assertEqual(r.classify("2026-12", NOW, 24, archive=True), "archive")
        for bad in ("2027-02", "2026-06-01", "2027-01-01T09:00:00+00:00"):
            with self.assertRaises(ValueError):
                r.classify(bad, NOW, 24, archive=True)

    def test_project_host_and_pdf_are_scoped(self):
        project = "https://humanprogress.org/genuine-analysis-article/"
        self.assertTrue(r.article_url(project, "cato.org"))
        self.assertFalse(r.article_url(project, "brookings.edu"))
        self.assertFalse(r.article_url(project.replace(".org", ".org.evil.org"), "cato.org"))
        pdf = "https://www.cgdev.org/sites/default/files/analysis.pdf"
        self.assertTrue(r.article_url(pdf, "cgdev.org"))
        for bad in (pdf + "?x", pdf.replace("files", "%2e%2e"), pdf.replace("files", "images")):
            self.assertFalse(r.article_url(bad, "cgdev.org"))
        self.assertFalse(r.allowed_resource("https://eu-asean.eu/random.pdf", "iiss.org", True))
        cfg = next(x for x in json.loads(r.CONFIG.read_text()) if x["domain"] == "iiss.org")
        doc = cfg["deposits"][0]
        self.assertFalse(r.allowed_resource(doc["pdf"], "iiss.org", False))
        with patch.object(r, "fetch", return_value=(doc["pdf"], b"changed")):
            with self.assertRaisesRegex(ValueError, "deposit changed"):
                r.deposited_report("iiss.org", doc, NOW)

    def test_publisher_feed_rejects_teasers_and_video(self):
        base = "https://www.chathamhouse.org"
        link = base + "/2026/12/financial-cooperation"
        def parse(tag, excerpt):
            feed = f"""<rss><channel><item><title>Digital finance</title><link>{link}</link>
            <pubDate>Wed, 16 Dec 2026 12:18:22 +0000</pubDate>
            <description><![CDATA[<span>{tag}</span>{excerpt}]]></description></item></channel></rss>"""
            return r.catalog_entries("chathamhouse.org", base, feed)
        self.assertFalse(parse("Video", BODY*10)[0])
        self.assertFalse(parse("Expert comment", BODY)[1])
        self.assertIn(link, parse("Expert comment", BODY*10)[1])

    def test_sitemap_order_does_not_change_publication_dates(self):
        site = "rusi.org"
        base = "https://www.rusi.org/explore-our-research/publications/commentary/"
        xml = '<urlset xmlns="urn:s">' + "".join(
            f"<url><loc>{base}article-{i}</loc><lastmod>2026-12-{i}</lastmod></url>" for i in (10, 12)) + "</urlset>"
        self.assertEqual(r.catalog_entries(site, base, xml), ([base+"article-12", base+"article-10"], {}))
        self.assertEqual(r.interleave([["a", "b", "c"], ["b", "d"]]), ["a", "b", "d", "c"])

    def test_publishers_actual_layouts(self):
        doc = think_text.extract('<h1>Report</h1><meta name="citation_pdf_url" content="www.rand.org/pub.pdf">',
                                 "https://www.rand.org/pubs/research_reports/rr1.html")
        self.assertEqual(doc["pdf"], "https://www.rand.org/pub.pdf")
        doc = think_text.extract("""<h1>Articles</h1>
            <a href="/about/chart.pdf">Chart</a>
            <a href="/fileadmin/pdfs/publikationen/paper.pdf">Study</a>
            <script type="application/ld+json">{"mainEntity":{"@type":"Article",
            "headline":"Public investment","datePublished":"2026-12-22"}}</script>""",
            "https://www.idos-research.de/en/books/article/public-investment/")
        self.assertEqual(doc["title"], "Public investment")
        self.assertTrue(doc["pdf"].endswith("paper.pdf"))
        doc = think_text.extract('<h1>Output</h1><time datetime="2026-12-01">12/2026</time>',
                                 "https://www.kielinstitut.de/publications/economic-output/")
        self.assertEqual(doc["publishedAt"], "2026-12")
