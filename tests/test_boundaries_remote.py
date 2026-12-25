import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from contextlib import contextmanager
from grade_delivery import boundaries, remote
from grade_delivery.dpdash import APIError
from grade_delivery.scheduling import SchedulePreferences, load_preferences, save_preferences, PowerAssertion


class BoundariesTests(unittest.TestCase):
    def test_paste_and_validation(self):
        expected = dict(zip("1234567", [0,20,35,45,55,70,80]))
        self.assertEqual(boundaries.parse("0,20,35,45,55,70,80"), expected)
        self.assertEqual(boundaries.parse("\n".join(f"{k}\t{v}%" for k,v in reversed(list(expected.items())))), expected)
        for value in ("0,20,35", "0,20,35,45,55,70,101", "0,20,35,45,45,70,80", "0,20,35,45,55,70,NaN"):
            with self.assertRaises(ValueError): boundaries.parse(value)

    def test_preview_apply_and_conflict(self):
        old = boundaries.parse("0,10,20,30,40,50,60")
        new = boundaries.parse("0,20,30,40,50,60,70")
        row = dict(id="math", name="Math", level="HL", boundaries=old)
        store = MagicMock()
        store.get.return_value = dict(enabled=True, account="fictional")
        @contextmanager
        def fake_store(home):
            yield MagicMock(), store
        client = MagicMock()
        client.subjects.return_value = [row]
        client.request.return_value = dict(subject=dict(row,boundaries=new),change=dict(status="pending"))
        with patch.object(boundaries,"integration_store",fake_store), patch.object(boundaries,"_client",return_value=client):
            reviewed = boundaries.preview(None,row,new)
            client.request.assert_not_called()
            self.assertIn("queued", boundaries.apply(None,reviewed))
            client.request.assert_called_once_with("/subjects/math",{"boundaries":new},method="PATCH")
            client.request.reset_mock()
            row["boundaries"] = boundaries.parse("0,11,22,33,44,55,66")
            with self.assertRaises(ValueError): boundaries.apply(None,reviewed)
            client.request.assert_not_called()


class RemoteTests(unittest.TestCase):
    def test_claim_disabled_no_network(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(remote,"_client") as client:
            self.assertIsNone(remote.claim(Path(tmp)))
            client.assert_not_called()

    def test_pair_rejects_wrong_account(self):
        store = MagicMock()
        store.get.return_value = dict(enabled=True,account="fictional")
        @contextmanager
        def fake_store(home):
            yield MagicMock(),store
        client = MagicMock()
        client.request.return_value = dict(account="other",code="gdp_"+"a"*43,expires_in=300)
        with tempfile.TemporaryDirectory() as tmp, patch.object(remote,"integration_store",fake_store), patch.object(remote,"_client",return_value=client):
            with self.assertRaises(APIError): remote.pair(Path(tmp))
            self.assertFalse((Path(tmp)/remote.FLAG).exists())
            store.put.assert_not_called()

    def test_power_preferences_and_assertion(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home/"schedule.json").write_text('{"enabled":true,"minutes":30}')
            self.assertFalse(load_preferences(home).keep_awake)
            save_preferences(home,SchedulePreferences(True,30,True))
            self.assertTrue(load_preferences(home).keep_awake)
        with patch("grade_delivery.scheduling.sys.platform","darwin"), patch("grade_delivery.scheduling.subprocess.Popen") as popen:
            assertion=PowerAssertion()
            popen.return_value.poll.return_value=None
            assertion.set_enabled(True)
            self.assertEqual(popen.call_args.args[0][:3],["/usr/bin/caffeinate","-s","-w"])
            assertion.set_enabled(False)
            popen.return_value.terminate.assert_called_once()
