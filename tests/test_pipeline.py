"""Cross-edition, date, input and archival checks, without SMTP or network."""
import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_edition
import daily
import wechat_public as wx


class PipelineTests(unittest.TestCase):
    def test_daily_export_is_the_same_batch_and_not_in_think(self):
        configs = wx.sources()
        now = datetime.now(wx.exchange.TZ)
        cfg = configs[0]
        url = 'https://mp.weixin.qq.com/s?' + urlencode({
            '__biz': cfg['wechatBiz'], 'mid': '1', 'idx': '1', 'sn': 'test'})
        item = dict(title='测试文章', link=url, summary='摘要',
                    publishedAt=(now - timedelta(minutes=10)).isoformat())
        group = dict(name=cfg['name'], category='wechat_mp', count=1, articles=[item])
        with TemporaryDirectory() as tmp, patch.object(
                wx, 'briefing', return_value=([group], [], configs)) as collect:
            folder = Path(tmp)
            daily.run('daily', [], 24, '2026-12-30', folder)
            daily.run('think', [], 24, '2026-12-30', folder)
            collect.assert_called_once()
            raw = json.loads((folder / 'daily.json').read_bytes())
            think = json.loads((folder / 'think.json').read_bytes())
            self.assertEqual(think['rssFeeds'], [])
            self.assertEqual(raw['rssConfiguredFeeds'], 25)
            end = datetime.fromisoformat(raw['fetchedAt'])
            self.assertEqual(wx.from_daily(raw, configs, end), ([group], end))
            with self.assertRaises(ValueError):
                wx.from_daily(raw, configs, end + timedelta(hours=2))
            with self.assertRaises(ValueError):
                wx.from_daily(dict(raw, wechatVerified=raw['wechatVerified'][:-1]), configs, end)
            with self.assertRaises(ValueError):
                wx.from_daily(dict(raw, windowHours=12), configs, end)

    def test_wrong_channel_and_broken_feed(self):
        cfg = wx.sources()[0]
        for result in ([], [dict(articles=[dict(link='https://mp.weixin.qq.com/s/bad')])]):
            with self.subTest(result=result), patch.object(
                    wx.fb, '_fetch_single_source', return_value=(result, None)):
                with self.assertRaises(RuntimeError):
                    wx.collect_sources([cfg], datetime.now(wx.exchange.TZ))

    def test_future_dates_excluded(self):
        now = datetime.now(wx.exchange.TZ)
        accepted = {'publishedAt': now.isoformat()}
        future = {'publishedAt': (now + timedelta(seconds=1)).isoformat()}
        feeds = [dict(articles=[accepted, future]), dict(articles=[future])]
        self.assertEqual(wx.fb.through(feeds, now), [dict(articles=[accepted], count=1)])

    def test_link_digest_and_wrong_edition_are_blocked(self):
        date = '2026-12-30'
        title = '# SignalBrief 全球智库观察 · ' + date
        text = title + '\n' + '- [标题](https://example.org)\n' * 100
        for edition in ('daily', 'think'):
            with self.assertRaises(ValueError):
                check_edition.validate(text, edition, date)
        body = '\n'.join('## ' + n + '、主题\n' + '核心事实 为什么值得关注 来源 研究结论' * 30
                         + f'[机构](https://example.org/{n})' for n in '一二三四')
        with self.assertRaises(ValueError):
            check_edition.validate(title + '\n' + body, 'think', date)
        with self.assertRaises(ValueError):
            check_edition.validate(title + '\n' + body + '公众号·测试', 'think', date)
