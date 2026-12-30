"""Offline checks for the daily WeChat handoff. No HTTP or Drive calls."""
import hashlib
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import wechat_public as wx


NOW = datetime(2026, 12, 30, 9, 40, tzinfo=timezone(timedelta(hours=8)))


def article(slug, age=1):
    return dict(title=slug, link=f"https://mp.weixin.qq.com/s/{slug}",
                publishedAt=(NOW - timedelta(hours=age)).isoformat(), summary="测试摘要")


def feed(*items):
    return dict(name="公众号·机器之心", category="wechat_mp", count=len(items),
                articles=list(items))


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "wechat-latest.json"

    def test_window_canonical_links_and_export_format(self):
        first = article("first", 24)
        duplicate = dict(first, link=first["link"] + "?scene=1#fragment")
        external = dict(first, link="https://example.org/story")
        items = feed(duplicate, first, external, article("expired", 25), article("future", -1))
        self.assertTrue(wx.refresh(self.path, NOW, [items]))
        self.assertEqual(json.loads(self.path.read_bytes()), {
            "version": 1, "exportedAt": NOW.isoformat(), "rssFeeds": [feed(first)]})

    def test_empty_or_seen_only_preserves_snapshot(self):
        self.assertFalse(wx.refresh(self.path, NOW, []))
        self.assertFalse(self.path.exists())
        first = article("first")
        self.assertTrue(wx.refresh(self.path, NOW, [feed(first, article("another"))]))
        before = self.path.read_bytes()
        later = NOW + timedelta(minutes=5)
        for batch in ([], [feed(article("expired", 25))], [feed(first)]):
            with self.subTest(batch=batch):
                self.assertFalse(wx.refresh(self.path, later, batch))
                self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(wx.refresh(self.path, later, [feed(first, article("new", 0))]))
        self.assertEqual(json.loads(self.path.read_bytes())["rssFeeds"][0]["count"], 2)

    def test_invalid_previous_snapshot_is_not_overwritten(self):
        before = b'{"version":1,'
        self.path.write_bytes(before)
        with self.assertRaises(ValueError):
            wx.refresh(self.path, NOW, [feed(article("new"))])
        self.assertEqual(self.path.read_bytes(), before)

    def test_staging_checksums_match_exact_bytes_and_leave_baseline_untouched(self):
        self.assertTrue(wx.refresh(self.path, NOW, [feed(article("first"))]))
        before = self.path.read_bytes()
        payload = before.rstrip(b"\n") + b"\n"
        for ending in (b"", b"\n", b"\r\n", b"\n\n"):
            with self.subTest(ending=ending):
                staged = self.path.parent / "new.json"
                staged.write_bytes(before.rstrip(b"\n") + ending)
                candidate, sha, size = wx.stage_candidate(staged, self.path.parent)
                self.assertEqual(candidate.read_bytes(), payload)
                self.assertEqual(size, len(payload))
                self.assertEqual(sha, hashlib.sha256(candidate.read_bytes()).hexdigest())
                self.assertEqual(json.loads(payload), json.loads(before))
                self.assertEqual(self.path.read_bytes(), before)

    def test_sensitive_content_does_not_replace_last_good_snapshot(self):
        wx.refresh(self.path, NOW, [feed(article("first"))])
        before = self.path.read_bytes()
        unsafe = dict(article("unsafe"), summary="pass_ticket=fixture")
        try:
            self.assertFalse(wx.refresh(self.path, NOW + timedelta(minutes=5), [feed(unsafe)]))
        except ValueError:
            pass
        self.assertEqual(self.path.read_bytes(), before)

    def test_single_fetch_failure_rejects_partial_batch(self):
        configs = [dict(name="公众号·" + name, category="wechat_mp", optional=True,
                        url=f"https://example.org/{i}.xml")
                   for i, name in enumerate(["机器之心", "财联社"])]
        responses = [([feed(article("partial"))], None), ([], {"error": "timeout"})]
        with patch.object(wx.fb, "_fetch_single_source", side_effect=responses) as retrieve:
            with self.assertRaises(RuntimeError):
                wx.collect_sources(configs, NOW)
        self.assertEqual(retrieve.call_count, 2)
        for call in retrieve.call_args_list:
            self.assertFalse(call.args[0].get("optional", False))


if __name__ == "__main__":
    unittest.main()
