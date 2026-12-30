"""Offline opt-out checks for both briefing editions."""
import hashlib
import io
import json
import os
import smtplib
import ssl
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email import message_from_string
from unittest.mock import mock_open, patch

from scripts import push_email as mail


class MailFilterTests(unittest.TestCase):
    def setUp(self):
        env = {"QQMAIL_EMAIL": "sender@example.org", "QQMAIL_AUTH_CODE": "dummy"}
        blocked = hashlib.sha256(b"removed@example.org").hexdigest()
        for p in (patch.dict(os.environ, env, clear=True),
                  patch.object(mail, "OPT_OUT_SHA256", {blocked})):
            p.start()
            self.addCleanup(p.stop)

    def test_to_bcc_and_additional_exclusions(self):
        os.environ.update(
            QQMAIL_TO="first@example.org; Removed <REMOVED@example.org>, second@example.org",
            QQMAIL_BCC="removed@example.org THIRD@EXAMPLE.ORG first@EXAMPLE.org",
            QQMAIL_EXCLUDE="third@example.org",
        )
        cfg = mail.load_config()
        self.assertEqual(cfg["to_email"], "first@example.org")
        self.assertEqual(cfg["recipients"], ["first@example.org", "second@example.org"])

    def test_bcc_stays_hidden_and_sender_can_still_authenticate(self):
        os.environ.update(QQMAIL_EMAIL="removed@example.org",
                          QQMAIL_TO="REMOVED@EXAMPLE.ORG",
                          QQMAIL_BCC="hidden@example.org")
        for edition, md in (("daily", "# Test"), ("think", "# SignalBrief 全球智库观察 · 2026-12-31")):
            with self.subTest(edition=edition), patch.object(mail.smtplib, "SMTP_SSL") as smtp, \
                    patch("builtins.open", mock_open(read_data=md)), \
                    patch("sys.argv", ["mailer", "--file", "dummy.md", "--edition", edition]):
                os.environ["QQMAIL_EXCLUDE"] = "removed@example.org"
                server = smtp.return_value
                server.sendmail.return_value = {}
                self.assertEqual(mail.main(), 0)
                server.login.assert_called_once_with("removed@example.org", "dummy")
                server.sendmail.assert_called_once()
                sender, recipients, payload = server.sendmail.call_args.args
                self.assertEqual(sender, "removed@example.org")
                self.assertEqual(recipients, ["hidden@example.org"])
                self.assertNotIn("hidden@example.org", payload)
                self.assertEqual(message_from_string(payload)["To"], "undisclosed-recipients:;")

    def test_no_sender_fallback_after_filtering(self):
        for env in ({"QQMAIL_EMAIL": "removed@example.org"},
                    {"QQMAIL_TO": "removed@example.org"},
                    {"QQMAIL_BCC": "removed@example.org"},
                    {"QQMAIL_EXCLUDE": "sender@example.org"}):
            with self.subTest(env=env), patch.dict(os.environ, env), \
                    patch.object(mail.smtplib, "SMTP_SSL") as smtp, patch("sys.argv", ["mailer"]):
                self.assertNotEqual(mail.main(), 0)
                smtp.assert_not_called()

    def test_file_config_and_legacy_list(self):
        os.environ.clear()
        os.environ["QQMAIL_EXCLUDE"] = "other@example.org"
        for field in ("bcc_emails", "to_emails"):
            cfg = {"email": "sender@example.org", "auth_code": "dummy",
                   "to_email": ["Removed@example.org", "keep@example.org"],
                   field: ["keep@EXAMPLE.ORG", "hidden@example.org", "other@example.org",
                           "removed@example.org", "local@example.org"],
                   "exclude_emails": ["local@example.org"]}
            with self.subTest(field=field), patch("builtins.open", mock_open(read_data=json.dumps(cfg))):
                result = mail.load_config()
                self.assertEqual(result["recipients"], ["keep@example.org", "hidden@example.org"])
                self.assertEqual(result["to_email"], "undisclosed-recipients:;")

    def test_think_only_subscriber_and_other_readers(self):
        os.environ.update(QQMAIL_TO="removed@example.org", QQMAIL_BCC="other@example.org")
        self.assertEqual(mail.load_config("daily")["recipients"], ["other@example.org"])
        self.assertEqual(mail.load_config("think")["recipients"],
                         ["removed@example.org", "other@example.org"])
        os.environ["QQMAIL_EXCLUDE"] = "other@example.org"
        self.assertEqual(mail.load_config("think")["recipients"], ["removed@example.org"])
        self.assertEqual(mail.load_config()["recipients"], [])

    def test_wrong_file_cannot_reach_think_only_subscriber(self):
        os.environ["QQMAIL_TO"] = "removed@example.org"
        with patch.object(mail.smtplib, "SMTP_SSL") as smtp, \
                patch("builtins.open", mock_open(read_data="# SignalBrief 每日信号简报 · 2026-12-30")), \
                patch("sys.argv", ["mailer", "--file", "daily.md", "--edition", "think"]):
            self.assertNotEqual(mail.main(), 0)
            smtp.assert_not_called()

    def test_unconfigured_recipient_default(self):
        self.assertEqual(mail.load_config()["recipients"], ["sender@example.org"])

    def test_cloud_requires_explicit_valid_recipients_and_env_credentials(self):
        for invalid in ({}, {"QQMAIL_TO": "  "}, {"QQMAIL_BCC": ",;"},
                        {"QQMAIL_TO": "removed@example.org"},
                        {"QQMAIL_TO": "ok@example.org; bad"},
                        {"QQMAIL_BCC": "ok@example.org\ninvalid@-foo.org"},
                        {"QQMAIL_TO": "ok@example.org", "QQMAIL_EMAIL": "sender"},
                        {"QQMAIL_TO": "ok@example.org", "QQMAIL_AUTH_CODE": " "},
                        {"QQMAIL_TO": "ok@example.org", "QQMAIL_EXCLUDE": "no-email"}):
            with self.subTest(env=invalid), patch.dict(os.environ, invalid), \
                    patch("builtins.open") as read:
                with self.assertRaises(ValueError) as error:
                    mail.load_cloud_config("daily")
                read.assert_not_called()
                self.assertNotIn("@", str(error.exception))
        with patch.dict(os.environ, GITHUB_ACTIONS="true"), patch("sys.argv", ["mailer"]), \
                patch.object(smtplib, "SMTP_SSL") as smtp:
            self.assertNotEqual(mail.main(), 0)
            smtp.assert_not_called()

    def test_cloud_filtering_and_normalization(self):
        os.environ.update(QQMAIL_TO="订户 <REMOVED@example.org>",
                          QQMAIL_BCC="other@example.org；Other@example.org skip@example.org",
                          QQMAIL_EXCLUDE="skip@example.org")
        daily = mail.load_cloud_config("daily")
        self.assertEqual(daily["recipients"], ["other@example.org"])
        self.assertEqual(daily["to_email"], "undisclosed-recipients:;")
        self.assertEqual(mail.load_cloud_config("think")["recipients"],
                         ["REMOVED@example.org", "other@example.org"])

    def test_verify_login_authenticates_only_with_verified_tls(self):
        cfg = mail.load_config()
        with patch.object(smtplib, "SMTP_SSL") as smtp, redirect_stderr(io.StringIO()) as logs:
            server = smtp.return_value
            self.assertTrue(mail.verify_login(cfg))
            server.login.assert_called_once_with("sender@example.org", "dummy")
            server.quit.assert_called_once()
            context = smtp.call_args.kwargs["context"]
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"dummy sender@example.org")
            self.assertFalse(mail.verify_login(cfg))
            for method in (server.mail, server.rcpt, server.data, server.sendmail, server.send_message):
                method.assert_not_called()
            self.assertIn("535", logs.getvalue())
            self.assertNotIn("@", logs.getvalue())
            self.assertNotIn("dummy", logs.getvalue())

    def test_smtp_outcomes_no_retries_or_sensitive_logs(self):
        os.environ.update(QQMAIL_BCC="one@example.org two@example.org")
        cfg = mail.load_cloud_config("daily")
        refused = {"one@example.org": (550, b"dummy")}
        for result, expected in (
            ({}, "accepted"),
            (refused, "partial"),
            (smtplib.SMTPRecipientsRefused(refused), "failed"),
            (smtplib.SMTPDataError(554, b"dummy"), "failed"),
            (smtplib.SMTPDataError(-1, b"dummy"), "unknown"),
            (smtplib.SMTPServerDisconnected("dummy"), "unknown"),
            (TimeoutError("dummy"), "unknown"),
            (None, "unknown"),
        ):
            with self.subTest(result=result), patch.object(smtplib, "SMTP_SSL") as smtp, \
                    redirect_stdout(io.StringIO()) as logs, redirect_stderr(logs):
                server = smtp.return_value
                server.quit.side_effect = smtplib.SMTPResponseException(-1, b"dummy")
                if isinstance(result, Exception):
                    server.sendmail.side_effect = result
                else:
                    server.sendmail.return_value = result
                self.assertEqual(mail.deliver(cfg, "# Test", "Test", "daily"), expected)
                server.sendmail.assert_called_once()
                server.close.assert_called_once()
                self.assertNotIn("@", logs.getvalue())
                self.assertNotIn("dummy", logs.getvalue())
                if expected == "partial":
                    self.assertIn("accepted=1, refused=1", logs.getvalue())

    def test_login_failure_is_definitely_unsent(self):
        with patch.object(smtplib, "SMTP_SSL") as smtp:
            server = smtp.return_value
            server.login.side_effect = TimeoutError()
            self.assertEqual(mail.deliver(mail.load_config(), "# Test", "Test", "daily"), "failed")
            server.sendmail.assert_not_called()


if __name__ == "__main__":
    unittest.main()
