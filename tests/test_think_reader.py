import json
import tempfile
import unittest
from pathlib import Path

from scripts import think_reader, think_research, think_text


class ReaderTests(unittest.TestCase):
    def test_private_text_never_exported_by_default(self):
        doc = {"link": "https://www.brookings.edu/articles/survey-evidence/",
               "title": "A </script> test", "text": "Private body. editor@example.org",
               "author": "private author", "institution": "Sample", "domain": "brookings.edu",
               "window": "background", "publishedAt": "2026-12-30", "bodyType": "html"}
        raw = dict(fetchedAt="2027-01-01", deepResearch=dict(articles=[doc]))
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder, "index.html")
            think_reader.export(raw, out)
            page = out.read_text(encoding="utf-8")
            self.assertNotIn("Private body", page)
            self.assertNotIn("private author", page)
            self.assertNotIn("A </script>", page)
            self.assertIn(doc["link"], page)
            with self.assertRaises(FileExistsError):
                think_reader.export(raw, out, True)
            local = Path(folder, "reader.html")
            think_reader.export(raw, local, True)
            self.assertIn("Private body", local.read_text(encoding="utf-8"))
            self.assertNotIn("editor@example.org", local.read_text(encoding="utf-8"))

    def test_links_are_plain_https(self):
        for value in ("file:///a", "https://example.net/x?token=abc", "https://foo@bar/path", "javascript:alert(1)"):
            self.assertFalse(think_reader.public_link(value))

    def test_institutional_project_requires_attribution(self):
        link = "https://www.criticalthreats.org/analysis/new-update-december-30-2026"
        html = ('<h1>Regional Update, December 30, 2026</h1><div class="analysis-by-line">Anna Jay</div>'
                '<article><p>Critical Threats Project at the American Enterprise Institute publishes this report.</p>'
                '<p>Records across two comparable years show very different outcomes.</p></article>')
        self.assertTrue(think_research.article_url(link, "aei.org"))
        self.assertFalse(think_research.article_url(link, "cato.org"))
        self.assertFalse(think_text.extract(html.replace("American Enterprise Institute", "other"), link))
        doc = think_text.extract(html, link)
        self.assertEqual((doc["publishedAt"], doc["author"]), ("2026-12-30", "Anna Jay"))

    def test_preverified_reports_stay_on_institution_domains(self):
        for cfg in json.loads(think_research.CONFIG.read_text()):
            for item in cfg.get("reports", []):
                self.assertTrue(think_research.article_url(item["link"], cfg["domain"]))
                self.assertTrue(item["link"].endswith(".pdf"))
                self.assertTrue(item.get("publishedAt") and item.get("author"))
