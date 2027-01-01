"""Separate weekly publications, older work and publisher feeds in an offline fixture."""
from datetime import datetime
from http.client import IncompleteRead
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import check_edition, generate_briefing_api, think_research as r


END = datetime.fromisoformat("2027-01-01T09:40:00+08:00")
URL = "https://www.heritage.org/education/commentary/research-news"
BODY = "".join(f"<p>Section {i} " + "Representative survey observations. " * 14 + "</p>" for i in range(8))


class WeekTests(unittest.TestCase):
    def test_catalog_does_not_confuse_a_quiet_week_with_a_blocked_page(self):
        page = """<article><h2><a href="/video/recording">Video</a></h2></article>
        <article><h2><a href="/article/disputed-islands">Islands &amp; policy</a></h2>
        <time datetime="2026-11-19T14:00:00-05:00"></time></article>"""
        base = "https://www.wilsoncenter.org/insight-analysis"
        with patch.object(r, "fetch", return_value=(base, page)) as get:
            self.assertEqual(r.wilson_leads(END - r.timedelta(days=7)), [])
            leads = r.wilson_leads(END - r.timedelta(days=80))
            self.assertEqual([d["title"] for d in leads], ["Islands & policy"])
            get.return_value = (base, "<h1>Browser verification</h1>")
            with self.assertRaisesRegex(ValueError, "no dated"):
                r.wilson_leads(END)

    def test_instant_and_partial_day(self):
        for stamp, expected in [
            ("2026-12-25T01:40Z", "current"), ("2026-12-25T01:39:59Z", "background"),
            ("2026-12-25", "background"), ("2026-12-26", "week_date"),
            ("2027-01-01", "week_date"), ("2026-12", "archive"),
        ]:
            self.assertEqual(r.classify(stamp, END, 168, archive=True), expected)
        self.assertEqual(r.classify("2026-11-20", END, 168, END.isoformat()), "background")
        self.assertEqual(r.classify("2026-12-31", END, 24), "background")
        for stamp in ("2027-01-02", "2027-01-01T01:40:01Z"):
            with self.assertRaises(ValueError):
                r.classify(stamp, END, 168)

    def test_counts_and_publication_gate_use_the_same_week(self):
        docs = [dict(publishedAt=d, window=r.classify(d, END, 168), bodyType="pdf", via="official",
                     text="survey " * 300, domain=f"sample{i}", author="A. Author", kind="research",
                     institution="Institute", title=f"Report {i}", link=URL+str(i))
                for i, d in enumerate(["2026-12-25", "2026-12-26", END.isoformat()])]
        counts = {}
        r.count_items(counts, docs)
        self.assertEqual([counts[k] for k in ("bodies", "week", "weekDate", "weekPDF")], [3, 2, 1, 2])
        raw = dict(fetchedAt=END.isoformat(), windowHours=168, deepResearch=dict(articles=docs))
        evidence = check_edition._sources(raw, END.date(), {a["link"] for a in docs}, r)
        self.assertEqual([evidence[a["link"]][1] for a in docs], [True, False, False])
        prompt = generate_briefing_api._think_input(raw)
        self.assertLess(prompt.index("周内发布（仅日期）"), prompt.index("背景"))

    def test_only_long_official_commentaries(self):
        def parse(body, link=URL):
            xml = f"""<rss><channel><item><title>Research news</title><link>{link}</link>
            <pubDate>Wed, 30 Dec 2026 12:00:00 +0000</pubDate>
            <description><![CDATA[{body}]]></description></item></channel></rss>"""
            return r.catalog_entries("heritage.org", "https://www.heritage.org/rss", xml)[1]
        self.assertFalse(parse(BODY + "Read the full report"))
        self.assertFalse(parse(BODY, URL.replace("/commentary/", "/report/")))
        doc = r.read_article("heritage.org", URL, "publisher-feed", "", END, 168, embedded=parse(BODY)[URL])
        self.assertEqual((doc["window"], doc["kind"]), ("current", "analysis"))
        with self.assertRaisesRegex(ValueError, "not research"):
            r.read_article("heritage.org", URL, "feed", "", END, 168,
                           embedded='<meta property="og:type" content="video.other">' + parse(BODY)[URL])

    def test_long_feed_leaves_room_for_research_catalog(self):
        leads = [dict(link=URL + str(i)) for i in range(25)]
        self.assertIn(URL, dict(r.candidates("heritage.org", leads, [URL])))

    def test_journal_review_is_never_counted_as_a_research_paper(self):
        base = "https://politique-etrangere.com/feed/"
        url = "https://politique-etrangere.com/2026/12/28/une-recension/"
        xml = f"""<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
            <item><title>Review</title><link>{url}</link><pubDate>Mon, 28 Dec 2026 08:00:00 +0000</pubDate>
            <content:encoded><![CDATA[<p>Cette recension analyse un ouvrage.</p>{BODY}]]></content:encoded>
            </item></channel></rss>"""
        self.assertFalse(r.catalog_entries("ifri.org", base, xml.replace("un ouvrage", "dans son intégralité"))[1])
        html = r.catalog_entries("ifri.org", base, xml)[1][url]
        doc = r.read_article("ifri.org", url, "publisher-feed", "", END, 168, embedded=html)
        stats = {}
        r.count_items(stats, [doc])
        self.assertEqual((stats["week"], stats["weekReview"], stats["weekResearchPDF"]), (1, 1, 0))

    def test_contributed_chapter_is_scoped(self):
        cfg = next(c for c in json.loads(r.CONFIG.read_text()) if c["domain"] == "iiss.org")
        record = next(x for x in cfg["deposits"] if x["link"] == r.CHAPTER)
        self.assertFalse(r.allowed_resource(record["pdf"]+"?download", "iiss.org", True))
        self.assertFalse(r.allowed_resource(record["pdf"], "dgap.org", True))
        with self.assertRaisesRegex(ValueError, "unapproved"):
            r.deposited_report("iiss.org", dict(record, pages=[1, 121]), END)
        data = b"%PDF-sample"
        chapter = dict(record, sha256=r.hashlib.sha256(data).hexdigest())
        with patch.object(r, "fetch", return_value=(record["pdf"], data)), \
                patch.object(r, "pdf_text", return_value=record["title"] + " " + BODY) as read:
            with self.assertRaisesRegex(ValueError, "unverified"):
                r.deposited_report("iiss.org", chapter, END)
            read.assert_called_once_with(data, 109, 121)

    def test_one_retry_for_short_read_but_none_for_access_restrictions(self):
        with patch.object(r.time, "sleep"), patch.object(r, "_fetch", side_effect=[
                IncompleteRead(b"partial"), (URL, BODY)]) as get:
            self.assertEqual(r.fetch(URL, "heritage.org"), (URL, BODY))
            self.assertEqual(get.call_count, 2)
        for code in (403, 429):
            with patch.object(r, "_fetch", side_effect=HTTPError(URL, code, "", {}, None)) as get:
                with self.assertRaises(HTTPError):
                    r.fetch(URL, "heritage.org")
                get.assert_called_once()
