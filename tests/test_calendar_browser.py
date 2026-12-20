"""Synthetic DOM regression for the ManageBac calendar, without real student data."""
import os
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright
from grade_delivery.source import calendar_entries, merge_calendar_dates


class CalendarBrowserTests(unittest.TestCase):
    def test_calendar_dates_and_overflow(self):
        with sync_playwright() as pw:
            if not Path(pw.chromium.executable_path).is_file():
                if os.environ.get("GRADE_REQUIRE_BROWSER_TEST") == "1":
                    self.fail("Chromium is required for release fixture test")
                self.skipTest("Playwright Chromium not installed")
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.route("https://example.test/calendar", lambda route: route.fulfill(
                    content_type="text/html", body="""
                    <table><tr><td class="fc-daygrid-day" data-date="2026-12-18">
                    <a class="fc-event-start fc-event-end" href="/student/classes/1/core_tasks/1">Task</a>
                    </td><td class="fc-daygrid-day" data-date="2027-01-05">
                    <a class="fc-event-start fc-event-end" href="/student/classes/1/core_tasks/2">Task</a>
                    <a class="fc-event-start fc-event-end" href="https://other.test/student/classes/1/core_tasks/3">Foreign</a>
                    <a class="fc-event-start" href="/student/classes/1/core_tasks/4">Multi-day</a>
                    <button class="fc-more-link" onclick="document.querySelector('.fc-more-popover').hidden=false">+1 more</button>
                    </td></tr></table>
                    <div class="fc-more-popover" hidden>
                      <button class="fc-popover-close" onclick="this.parentElement.hidden=true">Close</button>
                      <a class="fc-event-start fc-event-end" href="/student/classes/1/core_tasks/5">Overflow</a>
                    </div>
                    """))
                page.goto("https://example.test/calendar")
                entries = calendar_entries(page)
                found = {}
                merge_calendar_dates(entries, {f"/student/classes/1/core_tasks/{i}" for i in range(1, 6)}, found)
                self.assertEqual(found, {
                    "/student/classes/1/core_tasks/1": {"2026-12-18"},
                    "/student/classes/1/core_tasks/2": {"2027-01-05"},
                    "/student/classes/1/core_tasks/5": {"2027-01-05"},
                })
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
