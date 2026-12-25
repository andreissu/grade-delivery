"""Configuration regression tests; no external accounts or real email."""
import json
import sys
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch, Mock

from cryptography.fernet import Fernet
from grade_delivery import settings_service as svc
from grade_delivery.dpdash import APIError
from grade_delivery.config import save_settings, load_settings
from test_core import settings, row


class SettingsServiceTests(unittest.TestCase):
    def test_email_provider_fields(self):
        prior = settings()
        fields = asdict(prior)
        fields.update(sender="fictional@gmail.com", recipient="fictional@example.invalid")
        google = svc.email_settings(fields, "gmail", prior)
        self.assertEqual((google.smtp_host, google.smtp_port, google.smtp_user),
                         ("smtp.gmail.com", 465, "fictional@gmail.com"))
        self.assertEqual(google.installation_id, prior.installation_id)
        custom = svc.email_settings(asdict(prior), "custom", prior)
        self.assertEqual(custom, prior)
        with self.assertRaises(ValueError):
            svc.email_settings(asdict(prior), "gmail", prior)

    def test_save_reuses_credentials_and_preserves_identity(self):
        prior = settings()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "settings.json").write_text(json.dumps(asdict(prior)))
            key = Fernet.generate_key().decode()
            with patch("grade_delivery.config.sys.platform", "darwin"), \
                 patch("grade_delivery.config.keychain_get", side_effect=lambda _, item: key if item == "data-key" else "secret"), \
                 patch("grade_delivery.config.keychain_save") as save:
                changed = replace(prior, sender_name="Fictional Delivery")
                self.assertEqual(save_settings(home, changed, "", previous=prior), changed)
                self.assertEqual(load_settings(home), changed)
                save.assert_not_called()
                with self.assertRaises(ValueError):
                    save_settings(home, replace(changed, student_name="Different Student"), "", previous=changed)
                with self.assertRaises(ValueError):
                    save_settings(home, replace(changed, smtp_host="other.example.invalid"), "", previous=changed)
                self.assertEqual(load_settings(home), changed)

    def test_test_email_uses_fictional_event(self):
        with patch("grade_delivery.settings_service.load_settings", return_value=settings()), \
             patch("grade_delivery.settings_service.keychain_get", return_value="fictional"), \
             patch("grade_delivery.mailer.send") as send:
            self.assertIn("SMTP accepted", svc.test_saved_email(Path("/unused")))
            payload = send.call_args.args[-1]
            self.assertIn("Fictional test", payload[1][0][0])

    def test_dpdash_verify_only_then_confirm_and_disconnect(self):
        prior = settings()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "settings.json").write_text(json.dumps(asdict(prior)))
            key = Fernet.generate_key().decode()
            token = "dpd_" + "a" * 43
            subjects = [{"name":"Astronomy", "level":"HL", "id":"1"}]
            with patch("grade_delivery.settings_service.keychain_get", return_value=key), \
                 patch("grade_delivery.settings_service.keychain_save") as saved, \
                 patch("grade_delivery.dpdash.Client") as client:
                client.return_value.account.return_value = "fictional"
                client.return_value.subjects.return_value = subjects
                client.return_value.register_connection.return_value = True
                with svc.integration_store(home) as (_, store):
                    store.apply([row(12)], prior.recipient)
                result = svc.verify_connection(home, token)
                self.assertEqual(result["account"], "fictional")
                self.assertEqual(result["rows"][0]["subject"], "Astronomy HL")
                saved.assert_not_called()
                client.return_value.register_connection.assert_not_called()
                self.assertEqual(svc.integration_status(home), {})
                config = svc.enable_connection(home, token, result)
                saved.assert_called_once_with(prior.installation_id, "dpdash-api-key", token)
                self.assertTrue(config["enabled"])
                self.assertTrue(config["connection_registered"])
                client.return_value.register_connection.assert_called_once_with(True)
                self.assertFalse(config["assignments_enabled"])
                client.return_value.account.side_effect = [APIError("Missing assignment permissions"), "fictional"]
                with self.assertRaises(APIError):
                    svc.set_assignment_sync(home, "fictional", True)
                self.assertFalse(svc.integration_status(home)["assignments_enabled"])
                config = svc.set_assignment_sync(home, "fictional", True)
                self.assertTrue(config["assignments_enabled"])
                client.return_value.account.assert_called_with(assignments=True)
                client.return_value.account.reset_mock(side_effect=True)
                client.return_value.account.return_value = "fictional"
                self.assertFalse(svc.set_assignment_sync(home, "fictional", False)["assignments_enabled"])
                client.return_value.account.assert_not_called()
                self.assertTrue(svc.set_assignment_sync(home, "fictional", True)["assignments_enabled"])
                client.return_value.add_assignment.assert_not_called()
                config = svc.save_mapping(home, "fictional", {"Astronomy HL":"1"}, {"1"}, {"Astronomy HL"})
                self.assertEqual(config["mapping"], {"Astronomy HL":"1"})
                with self.assertRaises(ValueError):
                    svc.save_mapping(home, "different", {}, {"1"}, {"Astronomy HL"})
                config = svc.disable_connection(home)
                self.assertFalse(config["enabled"])
                client.return_value.register_connection.assert_called_with(False)
                self.assertFalse(config["assignments_enabled"])
                self.assertEqual(config["mapping"], {"Astronomy HL":"1"})
                client.return_value.add.assert_not_called()


@unittest.skipUnless(sys.platform == "darwin", "Requires Aqua Tk")
class SettingsScreenTests(unittest.TestCase):
    def test_both_pages_in_real_tk(self):
        import tkinter as tk
        from grade_delivery.gui import App
        from grade_delivery.settings_ui import DPDashPage
        prior = settings()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "settings.json").write_text(json.dumps(asdict(prior)))
            root = tk.Tk()
            try:
                with patch("grade_delivery.gui.DEFAULT_HOME", home):
                    app = App(root)
                    app.settings()
                    page = app.form_page
                    root.update()
                    self.assertEqual(page.collect(), prior)
                    self.assertEqual(page.password_entry.cget("show"), "•")
                    self.assertEqual(str(page.identity_widgets[0].cget("state")), "readonly")
                    page.provider.set("gmail")
                    page.provider_changed()
                    page.values["sender"].set("fictional@gmail.com")
                    self.assertEqual(page.collect().smtp_host, "smtp.gmail.com")
                    self.assertFalse(page.smtp_fields.winfo_manager())
                    page.provider.set("custom")
                    page.provider_changed()
                    self.assertEqual(page.smtp_fields.winfo_manager(), "pack")
                    app.overview()
                    # Replace background work for deterministic rendering; no Keychain or network.
                    def inline_job(self, message, action, done):
                        done({"enabled":True, "account":"fictional", "mapping":{}})
                    with patch.object(DPDashPage, "job", inline_job):
                        app.dpdash()
                        page = app.form_page
                        self.assertIn("fictional", page.connection.cget("text"))
                        self.assertEqual(page.assignment_state.cget("text"), "Off")
                        self.assertEqual(page.assignment_button.cget("text"), "Enable assignment sync")
                        page.set_config({"enabled":True, "account":"fictional", "mapping":{}, "assignments_enabled":True})
                        self.assertEqual(page.assignment_state.cget("text"), "Enabled")
                        self.assertEqual(page.assignment_button.cget("text"), "Disable assignment sync")
                        page.render_mapping({"account":"fictional", "subjects":[
                            {"id":"1","name":"Astronomy","level":"HL"}], "rows":[
                            {"subject":"Astronomy HL","level":"HL"}], "mapping": {}})
                        root.update()
                        self.assertIn("Astronomy", page.mapping_controls["Astronomy HL"].get())
                    app.overview()
                    self.assertIsNone(app.form_page)
                    app.schedule_settings()
                    schedule = app.form_page
                    root.update()
                    self.assertFalse(schedule.enabled.get())
                    schedule.enabled.set(True)
                    schedule.minutes.set("30")
                    with patch("grade_delivery.settings_ui.messagebox.askyesno", return_value=True):
                        schedule.save()
                    self.assertTrue(app.schedule.preferences.enabled)
                    self.assertEqual(app.schedule.preferences.minutes, 30)
                    self.assertFalse(app.schedule.due())
                    schedule.enabled.set(False)
                    schedule.save()
                    self.assertFalse(app.schedule.preferences.enabled)
            finally:
                root.destroy()
