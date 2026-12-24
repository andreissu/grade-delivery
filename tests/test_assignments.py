"""Fictional assignment tests; no ManageBac or DPDash account is contacted."""
from datetime import date, timedelta
import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from grade_delivery.dpdash import (APIError, ASSIGNMENT_SCOPES, SCOPES, Client,
    assignment_payload, configured_sync, sync_assignments)
from grade_delivery.source import collect, fetch
from grade_delivery.store import Store
from cryptography.fernet import Fernet
from test_core import row, settings, SCHOOL
from test_dpdash import SUBJECT, TOK

TODAY = date(2026, 12, 24)
DUE = "2027-01-03"


def upcoming(task=1, **overrides):
    fields = dict(upcoming=True, status="Pending", due_date=DUE, kind="Essay")
    fields.update(overrides)
    return row(task=task, **fields)


def fake_client():
    client = Mock()
    client.account.return_value = "fictional"
    client.subjects.return_value = [SUBJECT, TOK]
    client.grades.return_value = []
    client.assignments.return_value = []
    client.add_assignment.side_effect = lambda p: {
        "duplicate": False, "assignment": dict(p, id="fake:" + p["external_id"]),
        "change": {"id":"fictional", "status":"pending"}}
    return client


class AssignmentTests(unittest.TestCase):
    def run_sync(self, rows, client):
        return sync_assignments(rows, client, "fictional", {}, lambda _: None, today=TODAY)

    def test_collect_marks_only_exclusively_upcoming_tasks(self):
        page = Mock()
        current = [None]
        entries = {"past":[row(5, task=1), upcoming(2)],
                   "upcoming":[upcoming(2), upcoming(3)], "overdue":[upcoming(4)]}
        def goto(url, **kwargs):
            current[0] = url.rsplit("=", 1)[-1]
            return Mock(status=200, ok=True)
        def tiles(_):
            objects = []
            for record in entries[current[0]]:
                tile = Mock(record=record)
                tile.locator.return_value.count.return_value = 1
                objects.append(tile)
            result = Mock()
            result.count.return_value = len(objects)
            result.all.return_value = objects
            return result
        page.goto.side_effect = goto
        page.locator.side_effect = tiles
        page.get_by_text.return_value.is_visible.return_value = False
        with patch("grade_delivery.source.check_page"),              patch("grade_delivery.source.parse_tile", side_effect=lambda tile, *_: dict(tile.record)):
            records = collect(page, settings(), today=TODAY)
        self.assertEqual([r["id"] for r in records if r["upcoming"]], [upcoming(3)["id"]])

    def test_fetch_does_not_use_stale_deadline_for_upcoming_assignment(self):
        task = upcoming(due_date=None)
        with tempfile.TemporaryDirectory() as tmp, patch("grade_delivery.source.sync_playwright") as pw,              patch("grade_delivery.source.check_page"), patch("grade_delivery.source.collect", return_value=[task]):
            context = pw.return_value.__enter__.return_value.chromium.launch_persistent_context.return_value
            page = context.pages.__getitem__.return_value
            page.url = settings().school + "/student/tasks"
            page.goto.return_value.status = 200
            rows = fetch(settings(), Path(tmp), backfill_dates=True, known_dates={task["id"]:DUE})
            self.assertIsNone(rows[0]["due_date"])

    def test_api_contract_and_privacy(self):
        r = upcoming(feedback="Fictional private comment", kind="Essay")
        self.assertEqual(assignment_payload(r, SUBJECT, TODAY), {
            "title": "Fictional assignment", "due": DUE, "subject_id": SUBJECT["id"],
            "source": "Grade Delivery", "external_id": "managebac-assessment-1", "type": "essay"})
        self.assertNotIn("type", assignment_payload(upcoming(kind="Summative"), SUBJECT, TODAY))
        self.assertEqual(assignment_payload(upcoming(kind="TOK Exhibition"), TOK, TODAY)["type"], "tok-exhibition")
        for overrides in ({"due_date":None}, {"due_date":"2026-12-23"}, {"due_date":"2027-02-31"},
                          {"title":"<unsafe>"}, {"title":"a"*121}, {"title":"A &lt; B"}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                assignment_payload(upcoming(**overrides), SUBJECT, TODAY)

    def test_only_current_upcoming_ungraded_supported_tasks(self):
        client = fake_client()
        rows = [upcoming(), upcoming(2, status="Submitted"), upcoming(3, upcoming=False),
                upcoming(4, status="Unknown"), upcoming(5, mark=10, maximum=20),
                upcoming(6, status="Not Assessed Yet"), upcoming(7, due_date=None),
                upcoming(8, subject="Unmatched"), upcoming(9, due_date="2026-12-20")]
        counts = self.run_sync(rows, client)
        self.assertEqual(counts, {"added":2, "existing":0, "skipped":2, "unmapped":1, "uncertain":1})
        self.assertEqual({call.args[0]["external_id"] for call in client.add_assignment.call_args_list},
                         {"managebac-assessment-1", "managebac-assessment-6"})
        client.add.assert_not_called()
        client.account.assert_called_once_with(assignments=True)

    def test_unmapped_subjects_are_ignored_and_known_assignments_continue(self):
        client = fake_client()
        rows = [upcoming(1, subject="Advisory"), upcoming(2, subject="CAS"),
                upcoming(3, subject="Extended Essay"), upcoming(4, subject="Other"),
                upcoming(5, title="Known subject")]
        messages = []
        result = sync_assignments(rows, client, "fictional", {"Other":"removed-subject"},
                                  messages.append, today=TODAY)
        self.assertEqual(result, {"added":1, "existing":0, "skipped":0, "unmapped":4, "uncertain":0})
        client.add_assignment.assert_called_once()
        self.assertEqual(client.add_assignment.call_args.args[0]["subject_id"], SUBJECT["id"])
        self.assertIn("4 ignored (unmapped subjects)", messages[-1])

    def test_check_succeeds_with_ignored_subjects_but_not_real_failures(self):
        due = (date.today() + timedelta(days=7)).isoformat()
        cfg = settings()
        rows = [row(12, task=1, subject="Advisory", due_date=due),
                row(13, task=2, due_date=due),
                upcoming(3, subject="CAS", due_date=due),
                upcoming(4, subject="EE", due_date=due),
                upcoming(5, title="Known upcoming", due_date=due)]
        with tempfile.TemporaryDirectory() as tmp, Store(Path(tmp)/"db", Fernet.generate_key().decode(), SCHOOL, cfg.student_name) as store:
            store.apply(rows, cfg.recipient)
            store.put("dpdash", {"enabled":True, "account":"fictional", "mapping":{}, "assignments_enabled":True})
            client = fake_client()
            client.add.side_effect = lambda p: {"duplicate":False, "grade":dict(p, id="fake-grade")}
            messages = []
            with patch("grade_delivery.dpdash.Client", return_value=client), patch("grade_delivery.dpdash.keychain_get"):
                self.assertTrue(configured_sync(store, cfg, messages.append, current_rows=rows))
                client.add.assert_called_once()
                client.add_assignment.assert_called_once()
                self.assertIn("1 ignored (unmapped subjects)", messages[0])
                self.assertIn("2 ignored (unmapped subjects)", messages[1])
                # Missing verified dates for a known subject still need review.
                self.assertFalse(configured_sync(store, cfg, messages.append,
                                                 current_rows=[upcoming(6, due_date=None)]))
                client.add_assignment.side_effect = APIError("fictional API failure")
                self.assertFalse(configured_sync(store, cfg, messages.append,
                                                 current_rows=[upcoming(7, due_date=due)]))

    def test_repeat_and_changed_deadline_create_only(self):
        client = fake_client()
        current = upcoming()
        self.assertEqual(self.run_sync([current], client)["added"], 1)
        client.add_assignment.reset_mock()
        self.assertEqual(self.run_sync([current], client)["existing"], 1)
        self.assertEqual(self.run_sync([dict(current, due_date="2027-01-04")], client)["skipped"], 1)
        client.add_assignment.assert_not_called()

    def test_manual_match_and_conflict(self):
        client = fake_client()
        payload = assignment_payload(upcoming(), SUBJECT, TODAY)
        client.assignments.return_value = [dict(payload, id="manual", source=None, external_id=None)]
        self.assertEqual(self.run_sync([upcoming()], client)["existing"], 1)
        self.assertEqual(self.run_sync([upcoming(due_date="2027-01-05")], client)["skipped"], 1)
        client.add_assignment.assert_not_called()

    def test_deleted_by_user_tombstone(self):
        client = fake_client()
        client.add_assignment.side_effect = None
        client.add_assignment.return_value = {"duplicate":True, "status":"deleted_by_user"}
        self.assertEqual(self.run_sync([upcoming()], client)["existing"], 1)
        self.assertEqual(self.run_sync([upcoming()], client)["added"], 0)

    def test_account_and_read_errors_fail_closed(self):
        client = fake_client()
        client.account.return_value = "someone_else"
        with self.assertRaises(APIError): self.run_sync([upcoming()], client)
        client.assignments.assert_not_called()
        client.account.return_value = "fictional"
        client.assignments.side_effect = APIError("Incomplete")
        with self.assertRaises(APIError): self.run_sync([upcoming()], client)
        client.add_assignment.assert_not_called()

    def test_scopes_and_acknowledgement_shapes(self):
        c = Client("dpd_" + "a"*43)
        with patch.object(c, "request", return_value={"user":{"username":"fictional"}, "key":{"scopes":list(SCOPES)}}):
            self.assertEqual(c.account(), "fictional")
            with self.assertRaises(APIError): c.account(assignments=True)
        with patch.object(c, "request", return_value={"user":{"username":"fictional"}, "key":{"scopes":list(SCOPES | ASSIGNMENT_SCOPES)}}):
            self.assertEqual(c.account(assignments=True), "fictional")
        for result in ({"duplicate": True, "status":"deleted_by_user"},
                       {"duplicate":True, "assignment":{"id":"a"}},
                       {"duplicate":False, "assignment":{"id":"a"}, "change":{"status":"pending"}}):
            with patch.object(c, "request", return_value=result) as request:
                self.assertEqual(c.add_assignment({"title":"Fictional"}), result)
                request.assert_called_once_with("/assignments", {"title":"Fictional"})
        with patch.object(c, "request", return_value={"duplicate":False, "assignment":{"id":"a"}}):
            with self.assertRaises(APIError): c.add_assignment({})

    def test_paginated_list_and_incomplete_read(self):
        c = Client("dpd_" + "a"*43)
        with patch.object(c, "request", side_effect=[{"assignments":[{"id":"a"}],"total":2},
                                                    {"assignments":[{"id":"b"}],"total":2}]) as request:
            self.assertEqual(len(c.assignments()), 2)
            request.assert_called_with("/assignments?limit=500&offset=1")
        with patch.object(c, "request", return_value={"assignments":[], "total":2}):
            with self.assertRaises(APIError): c.assignments()
        with patch.object(c, "request", return_value={"assignments":[{"id":"a"}], "total":2}):
            with self.assertRaises(APIError): c.assignments()

    def test_legacy_config_does_not_send_assignments_and_pending_removals_are_excluded(self):
        store = Mock()
        config = {"enabled":True, "account":"fictional", "mapping":{}}
        store.get.side_effect = lambda k, *args: config if k == "dpdash" else {upcoming()["id"]:True}
        with patch("grade_delivery.dpdash.Client"), patch("grade_delivery.dpdash.keychain_get"), \
             patch("grade_delivery.dpdash.sync", return_value={"skipped":0}) as grades, \
             patch("grade_delivery.dpdash.sync_assignments", return_value={"skipped":0}) as assignments:
            self.assertTrue(configured_sync(store, settings(), current_rows=[upcoming()]))
            grades.assert_called_once()
            assignments.assert_not_called()
            config["assignments_enabled"] = True
            self.assertTrue(configured_sync(store, settings(), current_rows=[upcoming(), upcoming(2)]))
            self.assertEqual(assignments.call_args.args[0], [upcoming(2)])
            assignments.side_effect = APIError("fictional failure")
            self.assertFalse(configured_sync(store, settings(), lambda _:None, current_rows=[]))


if __name__ == "__main__":
    unittest.main()
