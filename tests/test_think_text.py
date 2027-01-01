"""Small synthetic publisher layouts. No network access or archived publisher text."""
import unittest

from scripts.think_text import extract


URL = "https://www.example.org/research/a-study"
BODY = ("<p>In 2024 the panel included <b>201</b> regions in three countries.</p>"
        "<h2>Results</h2><p>Replacing the control group lowered the effect by half.</p>")


class ThinkTextTests(unittest.TestCase):
    def test_visible_byline_and_publication_take_precedence_over_editor_and_revision(self):
        for byline in ('<strong class="article-author">By Ada Roy</strong>',
                       '<p class="gta-site-banner--expert-author lower"><span>By</span> '
                       '<span class="gta-embed--tax--expert">Ada Roy</span></p>'):
            with self.subTest(byline=byline):
                result = extract(f"""
                    <meta name="author" content="editor">
                    <meta property="article:modified_time" content="2026-12-31T20:00:00Z">
                    <script type="application/ld+json">
                        {{"@graph":[{{"@type":"WebPage","datePublished":"2021-02-03"}},
                        {{"@type":"NewsArticle","author":{{"name":"Editor"}},
                        "datePublished":"2026-11-17T08:48:34-05:00"}}]}}
                    </script>
                    <h1>Trade &amp; income</h1>{byline}
                    <article>{BODY}</article>""", URL)
                self.assertEqual(result["title"], "Trade & income")
                self.assertEqual(result["author"], "Ada Roy")
                self.assertEqual(result["publishedAt"], "2026-11-17T08:48:34-05:00")
                self.assertEqual(result["updatedAt"], "2026-12-31T20:00:00+00:00")
                self.assertIn("201 regions", result["text"])

    def test_research_recommendations_survive_but_related_links_do_not(self):
        result = extract(f"""
            <meta name="citation_publication_date" content="2026/12/22">
            <nav><p>Menu</p></nav><h1>Study</h1><div class="product-main">
            {BODY}<div class="recommendations"><h3>Recommendation</h3>
            <ul><li>Consider an alternative benchmark.</li></ul></div>
            <table><tr><th>Year</th><th>Rate</th></tr><tr><td>2017</td><td>8%</td></tr></table>
            <div class="related"><p>Other reading</p></div><aside>Join us</aside>
            <h2>Further reading</h2><p>Other titles</p></div>""", URL)
        self.assertEqual(result["publishedAt"], "2026-12-22")
        self.assertEqual(result["kind"], "research")
        self.assertIn("Recommendation\nConsider an alternative benchmark.", result["text"])
        self.assertIn("2017 | 8%", result["text"])
        self.assertNotRegex(result["text"], "Other|Menu|Join us|Further reading")

    def test_abstract_only_page_retains_first_party_pdf_but_never_calls_it_prose(self):
        result = extract(f"""
            <h1>Report</h1><article>
            <div class="abstract">{BODY}</div>
            <a href="https://example.org.evil.invalid/x.pdf">Referenced study</a>
            <a href="/files/report.pdf">Download</a>
            <div class="teaser">{BODY}</div></article>""", URL)
        self.assertEqual(result["text"], "")
        self.assertEqual(result["pdf"], "https://www.example.org/files/report.pdf")
        self.assertEqual(result["kind"], "research")

    def test_blockers_lists_and_events_are_not_research(self):
        for title, extra in (("Sorry, you have been blocked", ""),
                             ("Just a moment...", ""), ("Cart - Bookstore", ""),
                             ("Event", "/events/a"), ("Announcements", "/rusi-news/honours")):
            result = extract(f"<h1>{title}</h1>{BODY}", URL + extra)
            self.assertEqual(result["text"], "")
            self.assertEqual(result["kind"], "other")
        self.assertFalse(extract('<meta name="description" content="Summary">', URL)["text"])

    def test_chinese_visible_date_divs_and_author(self):
        paragraph = "这是一段合成数据，用来测试多层中文标签和统计数字在解析后能否保持原样。" * 2
        result = extract(f"""
            <title>研究</title><span class="ywXqTime">2026-12-22</span>
            <span class="ywXqZz">作者：甲</span><div class="TRS_Editor">
            <div>第一节{paragraph}</div><div>第二节{paragraph}</div></div>
            <div class="footer"><p>不应保留的页脚</p></div>""", URL)
        self.assertEqual(result["author"], "甲")
        self.assertEqual(result["publishedAt"], "2026-12-22")
        self.assertEqual(result["text"], "第一节" + paragraph + "\n第二节" + paragraph)

    def test_streamed_content_without_executing_scripts_or_using_revision_as_publication(self):
        result = extract(f"""
            <meta property="article:modified_time" content="2026-12-31">
            <h1>Article</h1><time class="updated" datetime="2026-12-31">Updated</time>
            <script>irrelevant()</script><div hidden><p>Hidden</p></div>
            <div hidden id="S:3"><div class="payload-richtext">{BODY}</div></div>
            <div class="line-clamp"><time datetime="2027-01-01"></time></div>""", URL)
        self.assertEqual(result["publishedAt"], "")
        self.assertIn("Results", result["text"])
        self.assertNotRegex(result["text"], "Hidden|irrelevant")

    def test_other_articles_cannot_supply_an_author_date_or_second_paragraph(self):
        result = extract(f"""
            <h1>Current paper</h1><script type="application/ld+json">
            {{"@type":"Article","url":"/research/other-study",
              "datePublished":"2027-01-01","author":"Other Author"}}
            </script><article><p>This short abstract has no complete research findings.</p></article>
            <aside><meta name="author" content="Sidebar"><p>Not related.</p></aside>
            <main>{BODY}</main>""", URL)
        self.assertEqual(result["publishedAt"], "")
        self.assertEqual(result["author"], "")
        self.assertEqual(result["text"], "")

    def test_working_paper_summary_and_commentary_contact_card(self):
        summary = extract(f'<h1>Research</h1><article>{BODY}</article><a href="/paper.pdf">PDF</a>',
                          "https://www.example.org/working-paper/study")
        self.assertEqual(summary["text"], "")
        self.assertTrue(summary["pdf"].endswith("paper.pdf"))
        result = extract(f"""
            <h1>Commentary</h1><article>{BODY}<h2>WRITTEN BY</h2>
            <h3>Ada Roy</h3><p>Media contact test@example.org</p></article>""",
                         "https://www.example.org/explore-our-research/publications/commentary/test")
        self.assertEqual(result["kind"], "analysis")
        self.assertEqual(result["author"], "Ada Roy")
        self.assertNotIn("Media contact", result["text"])
