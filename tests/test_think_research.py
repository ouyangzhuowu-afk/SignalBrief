"""Offline checks for discovery, evidence, time windows and model input."""
from datetime import datetime
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import generate_briefing_api as api
from scripts import think_research as research


NOW = datetime.fromisoformat("2027-01-01T14:00:00+08:00")
SITE = "brookings.edu"
LINK = "https://www.brookings.edu/articles/research-on-data-centers/"
SOURCE = {"name": "测试机构", "domain": SITE}
DOC = dict(title="Research on data centers", author="Test", kind="research",
           publishedAt="2026-12-31T20:00:00Z", text="正文" * 400)


class DiscoveryTests(unittest.TestCase):
    def test_configured_routes_cover_each_institution(self):
        sources = json.loads(research.CONFIG.read_text())
        self.assertEqual(set(research.PATHS), {s["domain"] for s in sources})
        self.assertTrue(research.article_url(LINK, SITE))
        for url in ("https://brookings.edu.evil.invalid/articles/my-article/", "http://brookings.edu/",
                    "https://user@brookings.edu/articles/my-article/", LINK + "?next=external",
                    "https://brookings.edu/events/a-new-conference/",
                    "https://brookings.edu/articles/a-new-podcast/"):
            self.assertFalse(research.article_url(url, SITE))
        with self.assertRaises(ValueError):
            research.SafeRedirect(SITE).redirect_request(None, None, 302, "", {},
                                                         "https://example.org/paper.pdf")

    def test_index_is_only_a_lead_and_mismatch_is_rejected(self):
        item = dict(title="Research on data centers - Brookings", link="https://news.google.com/test")
        options = research.candidates(SITE, [item], [LINK])
        self.assertEqual(options, [(LINK, ("index-match", "Research on data centers"))])
        with patch.object(research, "fetch", return_value=(LINK, "")), \
             patch.object(research.think_text, "extract", return_value=DOC):
            with self.assertRaisesRegex(ValueError, "headline mismatch"):
                research.read_article(SITE, LINK, "index-match", "An unrelated study", NOW, 24)

    def test_quiet_feed_still_discovers_and_deduplicates_official_articles(self):
        page = f'<a href="{LINK}">Research</a><a href="{LINK}#part">More</a>'
        raw = dict(rssFeeds=[], fetchedAt=NOW.isoformat(), windowHours=24)
        with patch.object(research, "fetch", side_effect=[("https://www.brookings.edu/", page),
                                                         (LINK, "<article>")]), \
             patch.object(research.think_text, "extract", return_value=DOC):
            result = research.enrich(raw, [SOURCE])["deepResearch"]
        self.assertEqual(result["coverage"][0]["tried"], 1)
        self.assertEqual(result["articles"][0]["window"], "current")
        self.assertEqual(result["articles"][0]["text"], DOC["text"])
        self.assertEqual(raw["rssFeeds"], [])

    def test_old_update_is_background_and_short_or_future_text_is_rejected(self):
        with patch.object(research, "fetch", return_value=(LINK, "")), \
             patch.object(research.think_text, "extract") as extract:
            for date in ("2026-12-31", "2026-11-17T12:00:00Z"):
                extract.return_value = dict(DOC, publishedAt=date, updatedAt=NOW.isoformat())
                article = research.read_article(SITE, LINK, "feed", "", NOW, 24)
                self.assertEqual(article["window"], "background")
            for attrs in (dict(publishedAt="2027-01-02"), dict(publishedAt="2026-11-30"),
                          dict(text="abstract only"), dict(kind="other")):
                extract.return_value = dict(DOC, **attrs)
                with self.assertRaises(ValueError):
                    research.read_article(SITE, LINK, "feed", "", NOW, 24)

    def test_missing_pdf_reader_or_unrelated_reference_is_not_a_body(self):
        abstract = dict(DOC, text="", pdf="https://www.brookings.edu/paper.pdf")
        with patch.object(research, "fetch", return_value=(LINK, "")), \
             patch.object(research.think_text, "extract", return_value=abstract), \
             patch.object(research, "pdf_text") as pdf:
            pdf.return_value = "Unrelated report " * 200
            with self.assertRaisesRegex(ValueError, "PDF title"):
                research.read_article(SITE, LINK, "feed", "", NOW, 24)
            pdf.return_value = DOC["title"] + "\n" + DOC["text"]
            self.assertEqual(research.read_article(SITE, LINK, "feed", "", NOW, 24)["bodyType"], "pdf")
            pdf.side_effect = ValueError("PDF reader unavailable")
            with self.assertRaises(ValueError):
                research.read_article(SITE, LINK, "feed", "", NOW, 24)

    def test_rate_limit_stops_requests_for_this_institution(self):
        with patch.object(research, "fetch", side_effect=HTTPError(LINK, 429, "slow", {}, None)) as get:
            stats, docs = research.collect_domain(SOURCE, [dict(link=LINK)], NOW, 24)
        get.assert_called_once()
        self.assertFalse(docs)
        self.assertEqual(stats["gaps"], {"HTTP 429": 1})

    def test_api_context_uses_body_not_index_and_includes_limitations(self):
        raw = dict(fetchedAt=NOW.isoformat(), windowHours=24, rssFeeds=[{"title": "INDEX ONLY"}])
        a = dict(DOC, window="current", institution="Test", domain=SITE, link=LINK,
                 text="METHOD " + "evidence " * 10000 + "LIMITATIONS")
        raw["deepResearch"] = {"articles": [a]}
        with self.assertRaises(ValueError):
            api._think_input(raw)
        raw["deepResearch"]["articles"].append(dict(a, domain="piie.com",
            link="https://www.piie.com/publications/working-papers/2026/example-study"))
        prompt = api._think_input(raw)
        self.assertNotIn("INDEX ONLY", prompt)
        self.assertIn("METHOD", prompt)
        self.assertIn("LIMITATIONS", prompt)
        self.assertIn("原文节选", prompt)
        self.assertLess(len(prompt), 85000)
