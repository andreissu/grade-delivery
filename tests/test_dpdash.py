"""Offline DPDash tests; never use a real token or student."""
import tempfile
import io
import json
from urllib.error import HTTPError
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from cryptography.fernet import Fernet
from grade_delivery.dpdash import USER_AGENT, Client, APIError, sync, make_payload, matching_existing, find_subject
from grade_delivery.source import (parse_due_date, parse_score, tile_due_date,
                                  merge_calendar_dates, calendar_due_dates, Limited)
from grade_delivery.store import Store
from test_core import row, SCHOOL

SUBJECT = {"id":"astronomy-hl","name":"Astronomy","level":"HL","section":"subject",
           "categories":[{"id":"test","label":"Test"}]}
TOK = {"id":"tok","name":"Theory of Knowledge","level":"Core","section":"tok","categories":[]}

class DPDashTests(unittest.TestCase):
    def setup_client(self):
        client=Mock()
        client.account.return_value="fictional"
        client.subjects.return_value=[SUBJECT,TOK]
        client.grades.return_value=[]
        client.add.side_effect=lambda payload: {"duplicate":False,"grade":dict(payload,id="api_fake")}
        return client

    def test_identifies_real_app_and_only_sets_content_type_for_post(self):
        c=Client("dpd_"+"a"*43)
        c.opener=Mock()
        c.opener.open.return_value=io.BytesIO(b'{}')
        with patch("grade_delivery.dpdash.time.sleep"):
            c.request("/me")
        req=c.opener.open.call_args.args[0]
        self.assertEqual(req.get_header("User-agent"), USER_AGENT)
        self.assertTrue(USER_AGENT.startswith("GradeDelivery/"))
        self.assertIsNone(req.get_header("Content-type"))
        c.opener.open.return_value=io.BytesIO(b'{}')
        with patch("grade_delivery.dpdash.time.sleep"):
            c.request("/grades", {"title":"Example"})
        req=c.opener.open.call_args.args[0]
        self.assertEqual(req.get_header("Content-type"), "application/json")
        self.assertEqual(req.get_method(),"POST")

    def test_register_connection_only_sends_boolean_and_checks_ack(self):
        c=Client("dpd_"+"a"*43)
        with patch.object(c, "request", return_value={"registered":True,"connected":True}) as request:
            self.assertTrue(c.register_connection(True))
            request.assert_called_once_with("/integrations/grade-delivery", {"connected":True})
        with patch.object(c, "request", return_value={"registered":False,"connected":True}):
            self.assertTrue(c.register_connection(False))
        with patch.object(c, "request", return_value={"registered":True,"connected":"true"}):
            with self.assertRaises(APIError): c.register_connection(True)
        with self.assertRaises(ValueError): c.register_connection("true")

    def test_cloudflare_403_diagnostic_is_safe(self):
        c=Client("dpd_"+"a"*43)
        c.opener=Mock()
        c.opener.open.side_effect=HTTPError("https://example.invalid",403,"Forbidden",{},
            io.BytesIO(json.dumps({"cloudflare_error":True,"error_code":1010,
                                   "detail":"secret text"}).encode()))
        with self.assertRaises(APIError) as ctx:
            c.request("/me")
        self.assertIn("Error 1010",str(ctx.exception))
        self.assertIn("/me",str(ctx.exception))
        self.assertNotIn("secret text",str(ctx.exception))
        self.assertNotIn(c.token,str(ctx.exception))
        self.assertEqual(ctx.exception.status,403)

    def test_scope_403_diagnostic(self):
        c=Client("dpd_"+"a"*43)
        c.opener=Mock()
        c.opener.open.side_effect=HTTPError("https://example.invalid",403,"Forbidden",{},
            io.BytesIO(b'{"error":{"code":"insufficient_scope","message":"secret text"}}'))
        with self.assertRaises(APIError) as ctx:
            c.request("/subjects")
        self.assertIn("Read subjects",str(ctx.exception))
        self.assertNotIn("secret text",str(ctx.exception))

    def test_due_dates(self):
        self.assertEqual(parse_due_date(["Due 19 December 2026"]), "2026-12-19")
        self.assertEqual(parse_due_date(["2026-12-19T23:59:00+02:00"]), "2026-12-19")
        self.assertEqual(parse_due_date(["Dec 19, 2026"]), "2026-12-19")
        self.assertIsNone(parse_due_date(["Today"]))
        self.assertIsNone(parse_due_date(["2026-12-19","2026-12-20"]))
        tile=Mock()
        tile.evaluate.return_value=["Due: 19 December 2026"]
        self.assertEqual(tile_due_date(tile),"2026-12-19")
        self.assertIn(r"\b",tile.evaluate.call_args.args[0])
        self.assertIn(r"\n",tile.evaluate.call_args.args[0])

    def test_clock_badge_dates(self):
        from datetime import date
        from grade_delivery.source import parse_clock_due_date
        today = date(2026, 12, 19)
        self.assertEqual(parse_clock_due_date("Dec 18, 5:00 PM", "past", today), "2026-12-18")
        self.assertEqual(parse_clock_due_date("Jan 10, 3:05 PM", "upcoming", today), "2027-01-10")
        self.assertEqual(parse_clock_due_date("Dec 17, 3:40 PM", "overdue", today), "2026-12-17")
        self.assertEqual(parse_clock_due_date("Dec 18, 5:00 PM", "past", date(2027, 1, 19),
                                             date(2027, 1, 12)), "2026-12-18")
        self.assertEqual(parse_clock_due_date("Jan 5, 10:20 AM", "upcoming", today,
                                             date(2026, 12, 30)), "2027-01-05")
        self.assertEqual(parse_clock_due_date("Dec 18, 2025, 5:00 PM", "past", today), "2025-12-18")
        self.assertIsNone(parse_clock_due_date("Feb 30, 5:00 PM", "past", today))
        self.assertIsNone(parse_clock_due_date("Graded Dec 18, 5:00 PM", "past", today))
        tile = Mock()
        tile.evaluate.side_effect = [[], ["Dec 18, 5:00 PM"]]
        self.assertEqual(tile_due_date(tile, "past", today), "2026-12-18")
        tile = Mock()
        tile.evaluate.side_effect = [[], ["Dec 18, 5:00 PM", "Dec 19, 5:00 PM"]]
        self.assertIsNone(tile_due_date(tile, "past", today))

    def test_calendar_resolves_exact_task_id_with_year(self):
        a="/student/classes/1/core_tasks/1"
        b="/student/classes/1/core_tasks/2"
        found={}
        merge_calendar_dates([(a,"2026-12-18"), (b,"2027-01-05"),
                              ("/student/classes/9/core_tasks/1","2025-12-18"),
                              (a,"2026-02-30"), (a,"Dec 18")], {a,b}, found)
        self.assertEqual(found,{a:{"2026-12-18"},b:{"2027-01-05"}})
        merge_calendar_dates([(a,"2025-12-18")], {a,b}, found)
        self.assertEqual(len(found[a]),2) # ambiguous date must not be sent

    def test_calendar_backtracks_and_stops_when_all_ids_found(self):
        a="/student/classes/1/core_tasks/1"
        b="/student/classes/1/core_tasks/2"
        page=Mock()
        page.goto.return_value.status=200
        page.goto.return_value.ok=True
        page.locator.return_value.first.get_attribute.return_value="2026-11-30"
        page.get_by_role.return_value.get_attribute.return_value="active"
        with patch("grade_delivery.source.check_page"), patch(
            "grade_delivery.source.calendar_entries", side_effect=[[(a,"2026-12-18")],[(b,"2026-11-10")]]
        ) as entries:
            from test_core import settings
            self.assertEqual(calendar_due_dates(page,settings(),{a,b},[]),
                             {a:"2026-12-18",b:"2026-11-10"})
        self.assertEqual(entries.call_count,2)
        page.get_by_role.assert_any_call("link",name="Previous Month",exact=True)
        page.goto.assert_called_once()

    def test_calendar_rate_limit_stops_navigation(self):
        from test_core import settings
        page=Mock()
        with self.assertRaises(Limited):
            calendar_due_dates(page,settings(),{"/student/classes/1/core_tasks/1"},["60"])
        page.goto.assert_not_called()

    def test_historical_deadline_enrichment_no_email(self):
        with tempfile.TemporaryDirectory() as d, Store(Path(d)/"db",Fernet.generate_key().decode(),SCHOOL,"Fictional") as store:
            historic=row(15,task=1)
            current=row(10,task=2)
            store.apply([historic,current],"student@example.invalid")
            first, changes=store.apply([current],"student@example.invalid",
                                    recovered_dates={historic["id"]:"2026-09-13"})
            self.assertFalse(first)
            self.assertEqual(changes,[])
            self.assertEqual(store.mail_status(),{})
            stored=store.unpack(store.db.execute("SELECT v FROM tasks WHERE id=?",(historic["id"],)).fetchone()[0])
            self.assertEqual(stored["due_date"],"2026-09-13")
            self.assertEqual(stored["mark"],15)

    def test_payload(self):
        payload=make_payload(row(0,due_date="2026-12-19",ib="1",kind="Test"),SUBJECT)
        self.assertEqual(payload,{"subject_id":"astronomy-hl","title":"Fictional assignment",
                        "date":"2026-12-19","source":"Grade Delivery","external_id":"managebac-assessment-1",
                        "score":0,"max_score":20,"grade":1,"category":"test"})
        with self.assertRaises(ValueError):make_payload(row(12),SUBJECT)
        with self.assertRaises(ValueError):make_payload(row(ib="7",due_date="2026-12-19"),SUBJECT)

    def test_tok(self):
        self.assertEqual(parse_score("B+", "B+",tok=True),("B+",None,None))
        r=row(ib="B+",subject="Theory of Knowledge",due_date="2026-12-05")
        self.assertEqual(find_subject(r,[SUBJECT,TOK],{}),TOK)
        self.assertEqual(make_payload(r,TOK)["grade"],"B+")

    def test_subject_match(self):
        self.assertEqual(find_subject(row(5),[SUBJECT],{}),SUBJECT)
        self.assertIsNone(find_subject(row(5,subject="Astronomy SL"),[SUBJECT],{}))
        self.assertEqual(find_subject(row(5,subject="Space Science"),[SUBJECT],{"Space Science":"astronomy-hl"}),SUBJECT)

    def test_backfill_manual_match_and_repeated_check(self):
        with tempfile.TemporaryDirectory() as d, Store(Path(d)/"db",Fernet.generate_key().decode(),SCHOOL,"Fictional") as store:
            r1=row(14,due_date="2026-10-01")
            r2=row(15,task=2,title="Second",due_date="2026-11-01")
            store.apply([r1,r2],"student@example.invalid")
            self.assertEqual(store.mail_status(),{})  # baseline stays silent
            client=self.setup_client()
            client.grades.return_value=[dict(make_payload(r1,SUBJECT),source=None,external_id=None)]
            result=sync(store,client,"fictional",{},lambda _:None)
            self.assertEqual(result,{"added":1,"existing":1,"skipped":0,"unmapped":0})
            sent=client.add.call_args.args[0]
            self.assertEqual(sent["date"],"2026-11-01")
            client.grades.return_value.append(dict(sent,id="api_fake"))
            client.add.reset_mock()
            self.assertEqual(sync(store,client,"fictional",{},lambda _:None)["existing"],2)
            client.add.assert_not_called()

    def test_account_mismatch(self):
        client=self.setup_client()
        with self.assertRaises(APIError):sync(Mock(),client,"wrong",{})
        client.add.assert_not_called()

    def test_retry_after_failure_and_duplicate(self):
        with tempfile.TemporaryDirectory() as d, Store(Path(d)/"db",Fernet.generate_key().decode(),SCHOOL,"Fictional") as store:
            store.apply([row(15,due_date="2026-12-01")],"student@example.invalid")
            client=self.setup_client()
            client.add.side_effect=APIError("network failure")
            with self.assertRaises(APIError):sync(store,client,"fictional",{})
            client.add.side_effect=lambda p:{"duplicate":True,"grade":dict(p,status="deleted_by_user")}
            self.assertEqual(sync(store,client,"fictional",{},lambda _:None)["existing"],1)

    def test_manual_conflict(self):
        p=make_payload(row(12,due_date="2026-12-19"),SUBJECT)
        self.assertIn("possible",matching_existing(p,[dict(p,source=None,external_id=None,date="2026-12-20")]))

    def test_pagination(self):
        c=Client("dpd_"+"a"*43)
        with patch.object(c,"request",side_effect=[{"grades":[{"id":"a"}],"total":2},{"grades":[{"id":"b"}],"total":2}]) as request:
            self.assertEqual(len(c.grades()),2)
            self.assertEqual(request.call_args.args[0],"/grades?limit=500&offset=1")

if __name__=="__main__":unittest.main()
