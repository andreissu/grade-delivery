"""Offline tests for schedule persistence, timing, and UI dispatch."""
import json
import queue
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from grade_delivery.scheduling import CheckSchedule, SchedulePreferences, load_preferences, save_preferences


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.clock = lambda: self.now

    def test_manual_default_and_no_immediate_check(self):
        schedule = CheckSchedule(clock=self.clock)
        self.now = 99999
        self.assertFalse(schedule.due())
        schedule.configure(SchedulePreferences(True, 15))
        self.assertFalse(schedule.due())
        self.now += 899
        self.assertFalse(schedule.due())
        self.now += 1
        self.assertTrue(schedule.due())

    def test_no_overlap_and_no_replay_after_missed_intervals(self):
        schedule = CheckSchedule(SchedulePreferences(True, 30), clock=self.clock)
        self.now = 10000
        self.assertTrue(schedule.due())
        schedule.started()
        self.assertFalse(schedule.due())
        self.now += 3600
        self.assertFalse(schedule.due())
        schedule.finished(True)
        self.assertFalse(schedule.due())
        self.now += 1800
        self.assertTrue(schedule.due())

    def test_failure_pauses_until_manual_success_or_explicit_save(self):
        schedule = CheckSchedule(SchedulePreferences(True, 60), clock=self.clock)
        schedule.started()
        schedule.finished(False)
        self.now = 99999
        self.assertTrue(schedule.paused)
        self.assertFalse(schedule.due())
        schedule.started()
        schedule.finished(True)
        self.assertFalse(schedule.paused)
        self.now += 3600
        self.assertTrue(schedule.due())
        schedule.finished(False)
        schedule.configure(SchedulePreferences(True, 30))
        self.assertFalse(schedule.paused)
        self.assertFalse(schedule.due())

    def test_disabling_clears_deadline_and_manual_checks_do_not_enable(self):
        schedule = CheckSchedule(SchedulePreferences(True, 15), clock=self.clock)
        schedule.configure(SchedulePreferences(False, 15))
        schedule.started()
        schedule.finished(True)
        self.now = 99999
        self.assertFalse(schedule.due())

    def test_private_preferences_roundtrip_and_invalid_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(load_preferences(home), SchedulePreferences())
            original = {"existing": "fictional"}
            (home / "settings.json").write_text(json.dumps(original))
            save_preferences(home, SchedulePreferences(True, 120))
            self.assertEqual(load_preferences(home), SchedulePreferences(True, 120))
            self.assertEqual((home / "schedule.json").stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads((home / "settings.json").read_text()), original)
            for invalid in ({"enabled": "true", "minutes": 15}, {"enabled": True, "minutes": 1},
                            {"enabled": True}, {"enabled": False, "minutes": 15.0}):
                (home / "schedule.json").write_text(json.dumps(invalid))
                with self.assertRaises(ValueError):
                    load_preferences(home)

    def test_gui_dispatch_defers_busy_and_settings(self):
        from grade_delivery.gui import App
        app = App.__new__(App)
        app.schedule = CheckSchedule(SchedulePreferences(True, 15), clock=self.clock)
        app.root = Mock()
        app.update_schedule_status = Mock()
        app.run = Mock()
        self.now = 900
        with tempfile.TemporaryDirectory() as tmp, patch("grade_delivery.gui.DEFAULT_HOME", Path(tmp)):
            (Path(tmp) / "settings.json").touch()
            app.busy = True
            app.form_page = None
            app.schedule_tick()
            app.run.assert_not_called()
            app.busy = False
            app.form_page = object()
            app.schedule_tick()
            app.run.assert_not_called()
            app.form_page = None
            app.schedule_tick()
            app.run.assert_called_once_with("check", scheduled=True)

    def test_menu_check_is_manual_and_preserves_open_form(self):
        from grade_delivery.gui import App
        app = App.__new__(App)
        app.show_window = Mock()
        app.run = Mock()
        app.busy = False
        app.form_page = object()
        app.menu_check()
        app.run.assert_not_called()
        app.form_page = None
        app.menu_check()
        app.run.assert_called_once_with("check")

    def test_native_commands_are_drained_by_tk_poll_and_quit_stops_dispatch(self):
        from grade_delivery.gui import App
        app = App.__new__(App)
        app.menu_commands = queue.SimpleQueue()
        app.menu_check = Mock()
        app.show_window = Mock()
        app.hide_window = Mock()
        app.close = Mock(side_effect=[False, True])
        for action in ("hide", "show", "check", "quit"):
            app.menu_commands.put(action)
        self.assertFalse(app.poll_menu_commands())
        app.hide_window.assert_called_once_with()
        app.show_window.assert_called_once_with()
        app.menu_check.assert_called_once_with()
        app.close.assert_called_once_with()
        app.menu_commands.put("quit")
        app.menu_commands.put("check")
        self.assertTrue(app.poll_menu_commands())
        self.assertEqual(app.menu_commands.get_nowait(), "check")

    @unittest.skipUnless(sys.platform == "darwin", "Requires native Cocoa and Aqua Tk")
    def test_native_status_item(self):
        import tkinter as tk
        from grade_delivery.menu_bar import MenuBar
        root = tk.Tk()
        menu = None
        try:
            commands = queue.SimpleQueue()
            menu = MenuBar(commands)
            root.update()
            self.assertTrue(menu.item.button().image() is not None or menu.item.button().title() == "MB")
            self.assertTrue(menu.item.isVisible())
            menu.update(busy=True, form_open=False, status="Working…")
            self.assertFalse(menu.check.isEnabled())
            menu.update(busy=False, form_open=True, status="Ready")
            self.assertFalse(menu.check.isEnabled())
            menu.update(busy=False, form_open=False, status="Ready")
            self.assertTrue(menu.check.isEnabled())
            for item, action in ((menu.check, "check"), (menu.show, "show"),
                                 (menu.hide, "hide"), (menu.quit, "quit")):
                menu.menu.performActionForItemAtIndex_(menu.menu.indexOfItem_(item))
                self.assertEqual(commands.get_nowait(), action)
            with self.assertRaises(queue.Empty):
                commands.get_nowait()
        finally:
            if menu:
                menu.close()
            root.destroy()
