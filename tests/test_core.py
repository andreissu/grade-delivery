"""Offline regression tests. No real student, browser profile or mail server."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import smtplib
import tempfile
import unittest
import uuid
from unittest.mock import patch

from cryptography.fernet import Fernet, InvalidToken

from grade_delivery.config import Settings, school_url, email_address, configure_email
from grade_delivery.source import Incomplete, parse_score, is_login_page, fetch, Limited, Expired
from grade_delivery.store import Store
from grade_delivery.mailer import build_message, send, result, test_event, Uncertain
from grade_delivery.__main__ import retry_after

SCHOOL = "https://example.managebac.com"


def settings():
    return Settings(str(uuid.uuid4()), SCHOOL, "Fictional Student", "smtp.example.invalid", 465,
                    "notifications@example.invalid", "notifications@example.invalid", "Grade Delivery",
                    "student@example.invalid")


def row(mark=None, *, task=1, **overrides):
    path = f"/student/classes/1/core_tasks/{task}"
    value = dict(id=path, url=SCHOOL + path, title="Fictional assignment", subject="Astronomy HL",
                 mark=mark, maximum=20 if mark is not None else None, ib=None, criteria=None,
                 feedback=None, status="graded" if mark is not None else "Not Assessed Yet")
    value.update(overrides)
    return value


class ConfigTests(unittest.TestCase):
    def test_school_url(self):
        self.assertEqual(school_url("https://example.managebac.com/"), SCHOOL)
        for invalid in ("http://example.managebac.com", "https://example.managebac.com.evil.invalid",
                        "https://user@example.managebac.com", "https://example.managebac.com:443",
                        "https://example.managebac.com/login", "https://example.managebac.com?q=1"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                school_url(invalid)

    def test_settings_validate_secure_port(self):
        with self.assertRaises(ValueError): replace(settings(), smtp_port=25)
        self.assertEqual(replace(settings(), smtp_port=587).smtp_port, 587)

    def test_gmail_setup(self):
        with patch("builtins.input", side_effect=["2", "student@gmail.com", "", ""]):
            cfg, gmail = configure_email(SCHOOL, "Fictional Student")
        self.assertTrue(gmail)
        self.assertEqual((cfg.smtp_host, cfg.smtp_port, cfg.smtp_user, cfg.sender, cfg.recipient),
                         ("smtp.gmail.com", 465, "student@gmail.com", "student@gmail.com", "student@gmail.com"))

    def test_custom_setup(self):
        with patch("builtins.input", side_effect=["3", "1", "sender@example.invalid", "smtp.example.invalid", "587", "", "", "recipient@example.invalid"]):
            cfg, gmail = configure_email(SCHOOL, "Fictional Student")
        self.assertFalse(gmail)
        self.assertEqual((cfg.smtp_host, cfg.smtp_port, cfg.smtp_user, cfg.recipient),
                         ("smtp.example.invalid", 587, "sender@example.invalid", "recipient@example.invalid"))

    def test_header_injection(self):
        with self.assertRaises(ValueError): email_address("student@example.invalid\nBcc: other@example.invalid")
        with self.assertRaises(ValueError): replace(settings(), sender_name="Grade Delivery\nBcc: someone")


class ParserTests(unittest.TestCase):
    def test_score_formats(self):
        self.assertEqual(parse_score("N/A"), (None, None, None))
        self.assertEqual(parse_score("Not Assessed Yet"), (None, None, None))
        ib, pts, rubric = parse_score("6 17 / 20 pts", "6")
        self.assertEqual((ib, pts.group(1), pts.group(2), rubric), ("6", "17", "20", None))
        self.assertEqual(parse_score("0 / 20 pts")[1].group(1), "0")
        self.assertEqual(parse_score("7", "7"), ("7", None, None))

    def test_rubric(self):
        ib, points, criteria = parse_score("A 4/8 B 6/8 Local Points: 10/16", "4")
        self.assertEqual(criteria, {"A": "4/8", "B": "6/8"})
        self.assertEqual(points.group(1), "10")
        self.assertIsNone(ib)

    def test_unknown_score_fails_closed(self):
        for raw, heading in [("N/A", "6"), ("A+", None), ("10/20 bananas", None), ("8", "8")]:
            with self.subTest(raw=raw), self.assertRaises(Incomplete): parse_score(raw, heading)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "state.sqlite"
        self.key = Fernet.generate_key().decode()
        self.store = Store(self.path, self.key, SCHOOL, "Fictional Student")
        self.recipient = settings().recipient

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def apply(self, rows): return self.store.apply(rows, self.recipient)

    def test_silent_baseline_and_one_notification(self):
        self.assertEqual(self.apply([row()]), (True, []))
        first, changes = self.apply([row(0)])
        self.assertFalse(first)
        self.assertEqual(changes[0][0], "New grade")
        self.assertEqual(self.apply([row(0)]), (False, []))
        self.assertEqual(self.store.mail_status(), {"pending":1})
        calls = []
        self.store.deliver(lambda *args: calls.append(args))
        self.store.deliver(lambda *args: calls.append(args))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.store.mail_status(), {"accepted":1})

    def test_feedback_and_mark_changes(self):
        self.apply([row(15)])
        _, events = self.apply([row(16, feedback="Fictional feedback")])
        self.assertEqual(events[0][0], "Grade updated · New feedback")
        self.assertEqual(events[0][1]["mark"], 15)

    def test_missing_row_does_not_remove_grade(self):
        self.apply([row(15), row(task=2)])
        self.assertEqual(self.apply([row(task=2)]), (False, []))
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 2)

    def test_two_explicit_removal_observations(self):
        self.apply([row(15)])
        self.assertEqual(self.apply([row()]), (False, []))
        self.assertEqual(self.apply([row()])[1][0][0], "Grade removed")

    def test_na_never_erases_grade(self):
        self.apply([row(15)])
        with self.assertRaises(Incomplete): self.apply([row(status="N/A")])
        self.assertEqual(self.apply([row(15)]), (False, []))

    def test_rollback_incomplete(self):
        self.apply([row(15), row(10, task=2)])
        with self.assertRaises(Incomplete): self.apply([row(16), row(status="Unknown", task=2)])
        self.assertEqual(self.store.mail_status(), {})
        self.assertEqual(self.apply([row(15), row(10, task=2)]), (False, []))

    def test_reject_invalid_points(self):
        self.apply([row(15)])
        for value in (float("nan"), float("inf"), -1, True):
            with self.subTest(value=value), self.assertRaises(Incomplete): self.apply([row(value)])

    def test_encrypted_payload_and_wrong_key(self):
        self.apply([row(15, feedback="private fictional phrase")])
        self.assertNotIn(b"private fictional phrase", self.path.read_bytes())
        with self.assertRaises(InvalidToken):
            Store(self.path, Fernet.generate_key().decode(), SCHOOL, "Fictional Student")

    def test_account_binding(self):
        with self.assertRaises(ValueError): Store(self.path, self.key, SCHOOL, "Different Student")

    def test_persistence(self):
        self.apply([row(15)])
        with Store(self.path, self.key, SCHOOL, "Fictional Student") as reopened:
            self.assertEqual(reopened.apply([row(15)], self.recipient), (False, []))

    def test_uncertain_delivery_requires_review(self):
        self.apply([row()]); self.apply([row(15)])
        def uncertain(*_): raise Uncertain()
        self.store.deliver(uncertain)
        self.assertEqual(self.store.mail_status(), {"review":1})
        self.store.deliver(lambda *_: self.fail("Uncertain delivery must not automatically retry"))
        mid = self.store.review_items()[0][0]
        self.store.resolve(mid, True)
        self.assertEqual(self.store.mail_status(), {"accepted":1})

    def test_definite_failure_remains_pending(self):
        self.apply([row()]); self.apply([row(15)])
        def failure(*_): raise TimeoutError()
        self.store.deliver(failure)
        self.assertEqual(self.store.mail_status(), {"pending":1})
        self.store.deliver(lambda *_: self.fail("Retry cooldown must be respected"))


class MailTests(unittest.TestCase):
    def test_sender_and_escaping(self):
        conf = settings()
        events = [["New grade", {}, row(17, feedback="<script>alert(1)</script>")]]
        message = build_message(conf, "test", 0, [conf.recipient, events])
        self.assertEqual(str(message["From"]), "Grade Delivery <notifications@example.invalid>")
        self.assertTrue(message.is_multipart())
        html = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("85.0%", html)
        self.assertEqual(result(row(0)), "0 / 20 (0.0%)")

    @patch("grade_delivery.mailer.smtplib.SMTP_SSL")
    def test_implicit_tls(self, smtp):
        conf = settings()
        smtp.return_value.send_message.return_value = {}
        send(conf, "fake-password", "id", 0, [conf.recipient, test_event()])
        smtp.return_value.login.assert_called_once_with(conf.smtp_user, "fake-password")
        self.assertEqual(smtp.return_value.send_message.call_args.kwargs["from_addr"], conf.sender)
        self.assertEqual(smtp.return_value.send_message.call_args.kwargs["to_addrs"], [conf.recipient])
        self.assertTrue(smtp.call_args.kwargs["context"].check_hostname)

    @patch("grade_delivery.mailer.smtplib.SMTP")
    def test_starttls_before_login(self, smtp):
        conf = replace(settings(), smtp_port=587)
        smtp.return_value.send_message.return_value = {}
        send(conf, "fake-password", "id", 0, [conf.recipient, test_event()])
        names = [entry[0] for entry in smtp.return_value.method_calls]
        self.assertLess(names.index("starttls"), names.index("login"))

    @patch("grade_delivery.mailer.smtplib.SMTP_SSL")
    def test_disconnected_after_send_is_uncertain(self, smtp):
        conf = settings()
        smtp.return_value.send_message.side_effect = smtplib.SMTPServerDisconnected()
        with self.assertRaises(Uncertain): send(conf, "fake-password", "id", 0, [conf.recipient, test_event()])

    def test_retry_after(self):
        self.assertEqual(retry_after("120"), 3600)
        self.assertEqual(retry_after("7200"), 7200)
        self.assertEqual(retry_after("invalid"), 3600)

class BrowserModeTests(unittest.TestCase):
    def test_login_origin(self):
        self.assertTrue(is_login_page(SCHOOL+"/login", SCHOOL))
        self.assertFalse(is_login_page("https://other.invalid/login", SCHOOL))
        self.assertFalse(is_login_page(SCHOOL+"/student/tasks", SCHOOL))

    def test_persistent_session_success(self):
        with tempfile.TemporaryDirectory() as d, patch("grade_delivery.source.sync_playwright") as pw, patch("grade_delivery.source.check_page"), patch("grade_delivery.source.collect", return_value=["fictional"]):
            launch=pw.return_value.__enter__.return_value.chromium.launch_persistent_context
            ctx=launch.return_value
            page=ctx.pages.__getitem__.return_value
            page.url=SCHOOL+"/student/tasks"
            page.goto.return_value.status=200
            self.assertEqual(fetch(settings(),Path(d),interactive=False),["fictional"])
            self.assertFalse(launch.call_args.kwargs["headless"])
            launch.assert_called_once()
            page.wait_for_url.assert_not_called()
            ctx.close.assert_called_once()

    def test_login_waits_in_same_context(self):
        with tempfile.TemporaryDirectory() as d, patch("grade_delivery.source.sync_playwright") as pw, patch("grade_delivery.source.check_page"), patch("grade_delivery.source.collect", return_value=["fictional"]):
            launch=pw.return_value.__enter__.return_value.chromium.launch_persistent_context
            ctx=launch.return_value
            page=ctx.pages.__getitem__.return_value
            page.url=SCHOOL+"/login"
            page.goto.return_value.status=200
            self.assertEqual(fetch(settings(),Path(d)),["fictional"])
            self.assertFalse(launch.call_args.kwargs["headless"])
            launch.assert_called_once()
            page.wait_for_url.assert_called_once()
            ctx.close.assert_called_once()

    def test_scheduled_login_stops_without_waiting_or_collecting(self):
        with tempfile.TemporaryDirectory() as d, patch("grade_delivery.source.sync_playwright") as pw, patch("grade_delivery.source.collect") as collect:
            launch = pw.return_value.__enter__.return_value.chromium.launch_persistent_context
            ctx = launch.return_value
            page = ctx.pages.__getitem__.return_value
            page.url = SCHOOL + "/login"
            page.goto.return_value.status = 200
            with self.assertRaisesRegex(Expired, "Sign-in required"):
                fetch(settings(), Path(d), interactive=False)
            page.wait_for_url.assert_not_called()
            collect.assert_not_called()
            ctx.close.assert_called_once()
            self.assertFalse(launch.call_args.kwargs["headless"])

    def test_access_denial_does_not_retry(self):
        with tempfile.TemporaryDirectory() as d, patch("grade_delivery.source.sync_playwright") as pw:
            launch=pw.return_value.__enter__.return_value.chromium.launch_persistent_context
            launch.return_value.pages.__getitem__.return_value.goto.return_value.status=403
            with self.assertRaises(Expired): fetch(settings(),Path(d))
            launch.assert_called_once()

if __name__ == "__main__": unittest.main()
