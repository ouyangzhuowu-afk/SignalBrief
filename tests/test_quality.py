"""Offline editorial checks. All prose and article routes below are synthetic fixtures."""
import re
import unittest
from email import message_from_string, policy
from pathlib import Path
from unittest.mock import patch

from scripts import check_edition as quality
from scripts import push_email


DAY = "2027-01-01"
URLS = ("https://www.brookings.edu/articles/test-article", "https://www.cato.org/blog/test-article")


def think_copy(day):
    def prose(topic, focus):
        return "".join(f"在{stage}，测试小组从{topic}的{focus}出发，分别核对{indicator}的原始口径与基准假设。"
                       for stage in ("调查前", "年末") for indicator in ("样本数量", "缺失比例"))

    parts = [f"# SignalBrief 全球智库观察 · {day}", "## 一、重点"]
    for topic, link in zip(("交通", "教育"), URLS):
        parts.extend([f"### 研究{topic}的试验", "作者：示例团队", f"原文日期：{day}",
                      "核心事实与数据：" + prose(topic, "基线"),
                      "**证据与方法**：" + prose(topic, "实证"),
                      "为什么值得关注：" + prose(topic, "决策意义"),
                      "局限：" + prose(topic, "外推条件"), f"来源：[试验机构]({link})"])
    for num, topic in zip("二三四", ("比较", "应用", "跟踪")):
        parts.extend([f"## {num}、{topic}", prose(topic, "比较口径"), prose(topic, "识别策略")])
    return "\n\n".join(parts) + "\n"


def collection():
    return {"fetchedAt": DAY + "T09:40:00+08:00", "windowHours": 24,
            "deepResearch": {"articles": [
                {"link": link, "text": "These are synthetic, offline article bodies. " * 40,
                 "title": "Test", "author": "Test team", "publishedAt": DAY + "T00:00:00Z"}
                for link in URLS]}}


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.md = think_copy(DAY)

    def test_two_sources_are_enough_and_bold_labels_work(self):
        quality.validate(self.md, "think", DAY)
        quality.validate(self.md.replace("作者：", "**研究团队：** "), "think", DAY, collection())

    def test_analysis_reaches_both_mail_parts_without_sending(self):
        cfg = {"email": "sender@example.org", "recipients": ["reader@example.org"],
               "to_email": "reader@example.org"}
        with patch.object(push_email.smtplib, "SMTP_SSL") as smtp:
            payload = push_email._payload(cfg, self.md, "Test", "think")
            smtp.assert_not_called()
        mail = message_from_string(payload, policy=policy.default)
        self.assertEqual(mail.get_body(("plain",)).get_content(), self.md)
        html = mail.get_body(("html",)).get_content()
        for paragraph in self.md.splitlines():
            if paragraph and not paragraph.startswith(("#", "来源：")):
                self.assertIn(paragraph.replace("**", ""), re.sub("<[^>]+>", "", html))
        for url in URLS:
            self.assertIn(f'href="{url}"', html)

    def test_past_index_editions_rejected_daily_editions_unchanged(self):
        outputs = Path(__file__).resolve().parents[1] / "outputs"
        for day in ("2026-12-31", "2027-01-01"):
            with self.subTest(day=day):
                quality.validate((outputs / f"{day}.md").read_text(encoding="utf-8"), "daily", day)
                old = (outputs / "think-tanks" / f"{day}.md").read_text(encoding="utf-8")
                with self.assertRaises(ValueError):
                    quality.validate(old, "think", day)

    def test_direct_research_links_and_institution_diversity_required(self):
        for invalid in ("https://news.google.com/articles/abc", "https://www.cato.org/",
                        "https://www.cato.org/events/lecture", "https://www.cato.org/cart",
                        "https://www.cato.org.invalid/blog/sample", "https://other.org/cato.org",
                        "https://www.cato.org/donate", "https://www.cato.org/research",
                        "https://www.brookings.edu/articles/another", URLS[0]):
            with self.subTest(link=invalid), self.assertRaises(ValueError):
                quality.validate(self.md.replace(URLS[1], invalid), "think", DAY)

    def test_each_lead_needs_all_fields_and_actual_explanation(self):
        for field in ("作者", "原文日期", "核心事实与数据", "证据与方法", "为什么值得关注", "局限", "来源"):
            md = re.sub(r"^.*?" + field + r".*$", field + "：待核", self.md, count=1, flags=re.M)
            with self.subTest(field=field), self.assertRaises(ValueError):
                quality.validate(md, "think", DAY)

    def test_padding_and_diagnostics_are_not_analysis(self):
        prefix = self.md.split("## 二、")[0]
        repeated = "\n".join(f"## {n}、标题\n" + "只列标题没有提供分析。" * 50 for n in "二三四")
        for md in (prefix + repeated, self.md + "本轮没有足够的官网正文。",
                   self.md.replace("局限：", "局限：索引待回溯。", 1), self.md + "公众号·测试"):
            with self.assertRaises(ValueError):
                quality.validate(md, "think", DAY)

    def test_collection_binds_all_links_even_outside_first_section(self):
        raw = collection()
        extra = self.md + "[补充](" + URLS[0] + "-other)"
        for md, data in ((extra, raw), (self.md, {}), (self.md, dict(raw, fetchedAt="2026-12-31T00:00:00Z"))):
            with self.assertRaises(ValueError):
                quality.validate(md, "think", DAY, data)
        for field, value in (("text", ""), ("text", "只有标题"), ("title", " "), ("kind", "other"),
                             ("publishedAt", "2027-01-01T04:00:00Z"),
                             ("publishedAt", "2026-12-31T23:00:00Z")):
            data = collection()
            data["deepResearch"]["articles"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                quality.validate(self.md, "think", DAY, data)

    def test_source_day_and_window_are_separate(self):
        raw = collection()
        item = raw["deepResearch"]["articles"][0]
        md = self.md.replace("原文日期：" + DAY, "原文日期：2026-12-31", 1)
        item["publishedAt"] = "2026-12-31T20:10:00-05:00"  # Beijing Jan 1, 09:10
        quality.validate(md, "think", DAY, raw)
        for stamp in ("2026-12-31", "2026-12-31T01:39:59Z", "2026-12-31T09:45:00"):
            item["publishedAt"] = stamp
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                quality.validate(md.replace("局限：", "局限：在该背景下，", 1), "think", DAY, raw)
            quality.validate(md.replace("### ", "### 背景 · ", 1), "think", DAY, raw)

    def test_chinese_body_and_window_boundaries(self):
        raw = collection()
        item = raw["deepResearch"]["articles"][0]
        item["text"] = "证" * 600
        item["publishedAt"] = "2026-12-31T01:40:00Z"
        md = self.md.replace("原文日期：" + DAY, "原文日期：2026-12-31", 1)
        quality.validate(md, "think", DAY, raw)
        item["text"] = "证" * 599
        with self.assertRaises(ValueError):
            quality.validate(md, "think", DAY, raw)
