"""Exercise delivery against a private local Git remote and a fake SMTP sender."""
import json
import os
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import cloud_delivery as delivery
from tests.test_quality import think_copy


NOW = datetime(2026, 12, 31, 10, tzinfo=timezone(timedelta(hours=8)))
DAY = NOW.date().isoformat()
DATE_FILE = Path("outputs/.delivery-date")
STATE_FILE = Path("outputs/.delivery.json")


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.PIPE, encoding="utf-8").strip()


class CloudDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        self.start(patch.dict(os.environ, {
            "PATH": os.environ["PATH"], "HOME": temp.name, "GIT_ALLOW_PROTOCOL": "file",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        }, clear=True))
        git("init", "--bare", "-b", "main", "origin.git")
        git("init", "-b", "main", "work")
        os.chdir("work")
        git("config", "user.name", "Offline Test")
        git("config", "user.email", "offline@example.org")
        git("remote", "add", "origin", "../origin.git")
        Path("outputs/think-tanks").mkdir(parents=True)
        body = "".join(f"\n## {n}、主题\n" + "核心事实 为什么值得关注 来源 研究结论" * 30
                       + f"[来源](https://example.org/{n})\n" for n in "一二三四")
        Path("outputs", DAY + ".md").write_text(f"# SignalBrief 每日信号简报 · {DAY}\n" + body,
                                              encoding="utf-8")
        Path("outputs/think-tanks", DAY + ".md").write_text(think_copy(DAY), encoding="utf-8")
        self.commit()
        self.start(patch.object(delivery, "report"))
        self.clock = self.start(patch.object(delivery, "now_beijing", return_value=NOW))
        self.config = self.start(patch.object(delivery.push_email, "load_cloud_config",
                                              return_value={"recipients": ["fake@example.org"]}))
        self.send = self.start(patch.object(delivery.push_email, "deliver", return_value="accepted"))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def commit(self):
        git("add", "outputs")
        git("commit", "-m", "fixture")
        git("push", "-u", "origin", "main")

    def remote_state(self):
        def read(path):
            return git("--git-dir=../origin.git", "show", "main:" + path.as_posix())
        self.assertEqual(read(DATE_FILE), DAY)
        state = json.loads(read(STATE_FILE))
        self.assertEqual(state["date"], DAY)
        return state["editions"]

    def expect_problem(self):
        try:
            result = delivery.send_day(DAY)
        except RuntimeError:
            return
        self.assertNotEqual(result, 0)

    def test_reserve_before_each_send_and_retry_only_definite_failure(self):
        snapshots = []
        results = iter(("failed", "accepted", "accepted"))

        def smtp(cfg, md_content, title, edition):
            self.assertTrue(md_content.startswith("# " + title + "\n"))
            snapshots.append(self.remote_state())
            self.assertEqual(snapshots[-1][edition], "reserved")
            return next(results)

        self.send.side_effect = smtp
        self.expect_problem()
        self.assertEqual(self.remote_state(), {"daily": "failed", "think": "accepted"})
        self.assertEqual(delivery.send_day(DAY), 0)
        self.assertEqual(delivery.send_day(DAY), 0)
        self.assertEqual(snapshots, [
            {"daily": "reserved"},
            {"daily": "failed", "think": "reserved"},
            {"daily": "reserved", "think": "accepted"},
        ])
        self.assertEqual(self.remote_state(), {"daily": "accepted", "think": "accepted"})

    def test_partial_and_unknown_do_not_retry(self):
        self.send.side_effect = ["partial", "unknown"]
        self.expect_problem()
        self.expect_problem()
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.remote_state(), {"daily": "partial", "think": "unknown"})

    def test_zero_daily_readers_is_an_error_but_think_still_sends(self):
        self.config.side_effect = [delivery.push_email.NoRecipients(),
                                   {"recipients": ["fake@example.org"]}]
        self.expect_problem()
        self.assertEqual(self.send.call_args.args[-1], "think")
        self.send.assert_called_once()
        self.assertEqual(self.remote_state(), {"think": "accepted"})

    def test_preflight_only_logs_in_if_both_lists_pass(self):
        with patch.object(delivery.push_email, "verify_login", return_value=True) as login:
            self.assertEqual(delivery.mail_check(), 0)
            self.config.side_effect = delivery.push_email.NoRecipients()
            self.assertNotEqual(delivery.mail_check(), 0)
            login.assert_called_once()
        self.send.assert_not_called()
        self.assertFalse(DATE_FILE.exists() or STATE_FILE.exists())

    def test_planning_missing_copy_and_late_arrival(self):
        self.assertEqual(delivery.plan(NOW, "schedule", False), "ready")
        path = Path("outputs", DAY + ".md")
        path.unlink()
        later = NOW + timedelta(minutes=35)
        self.assertEqual(delivery.plan(NOW, "schedule", False), "wait")
        self.assertEqual(delivery.plan(later, "push", True), "wait")
        self.assertEqual(delivery.plan(later, "schedule", True), "generate")
        with self.assertRaises(delivery.PlanError):
            delivery.plan(later, "schedule", False)
        git("restore", str(path))
        self.assertEqual(delivery.plan(later, "push", False), "ready")

    def test_plan_checks_receipts_and_rolls_over_next_day(self):
        DATE_FILE.write_text(DAY)
        def status(outcome):
            STATE_FILE.write_text(json.dumps({"date": DAY,
                "editions": {"daily": "accepted", "think": outcome}}))
        status("accepted")
        self.assertEqual(delivery.plan(NOW, "schedule", False), "done")
        self.assertEqual(delivery.read_results("2027-01-01"), {})
        status("failed")
        self.assertEqual(delivery.plan(NOW, "schedule", False), "ready")
        for value in ("reserved", "unknown", "partial", "corrupt"):
            status(value)
            with self.assertRaises(ValueError):
                delivery.plan(NOW, "schedule", False)

    def test_interrupted_reservation_does_not_block_other_edition(self):
        # SMTP accepts daily, but a concurrent edit prevents saving its receipt.
        def smtp(*args, **kwargs):
            self.advance_remote()
            return "accepted"

        self.send.side_effect = smtp
        self.expect_problem()
        self.assertEqual(self.remote_state(), {"daily": "reserved"})
        git("switch", "-c", "next-run", "origin/main")
        self.send.side_effect = None
        self.expect_problem()
        self.assertEqual([call.args[-1] for call in self.send.call_args_list], ["daily", "think"])
        self.assertEqual(self.remote_state(), {"daily": "reserved", "think": "accepted"})

    def test_legacy_claim_blocks_both_editions(self):
        DATE_FILE.write_text(DAY)
        self.commit()
        self.expect_problem()
        self.send.assert_not_called()

    def advance_remote(self):
        other = git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "concurrent update")
        git("push", "origin", other + ":refs/heads/main")

    def test_non_fast_forward_cannot_send(self):
        self.advance_remote()
        self.expect_problem()
        self.send.assert_not_called()

    def test_wrong_beijing_time_or_invalid_config_cannot_claim(self):
        for now in (NOW - timedelta(seconds=1), NOW + timedelta(days=1)):
            self.clock.return_value = now
            self.expect_problem()
        self.clock.return_value = NOW
        self.config.side_effect = ValueError("invalid credentials")
        self.expect_problem()
        self.send.assert_not_called()
        self.assertFalse(DATE_FILE.exists() or STATE_FILE.exists())

    def test_midnight_during_reservation_blocks_smtp(self):
        self.clock.side_effect = lambda: NOW + timedelta(days=1) if DATE_FILE.exists() else NOW
        self.expect_problem()
        self.send.assert_not_called()
        self.assertEqual(self.remote_state(), {"daily": "reserved"})

    def test_unedited_material_cannot_claim(self):
        for path in Path("outputs").rglob("*.md"):
            path.write_text("# Link digest")
        self.commit()
        self.expect_problem()
        self.send.assert_not_called()
        self.assertFalse(DATE_FILE.exists() or STATE_FILE.exists())
