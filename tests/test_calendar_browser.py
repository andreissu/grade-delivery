"""Synthetic DOM regression for the ManageBac calendar, without real student data."""
import os
from datetime import date
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright
from grade_delivery.source import calendar_entries, merge_calendar_dates, collect


class CalendarBrowserTests(unittest.TestCase):
    def test_direct_task_cards_and_pagination(self):
        from test_core import settings
        from urllib.parse import urlsplit, parse_qs

        def card(task, deadline):
            return f"""<div class="f-task-tile">
              <a class="f-tile__title-link" href="/student/classes/1/core_tasks/{task}">Fictional assignment {task}</a>
              <div class="hstack gap-2 flex-wrap f-truncate">
                <a href="/student/classes/1">Physics HL</a>
                <span><svg class="fi fi-clock"></svg> {deadline}</span>
              </div>
              <div class="f-task-score"><h4>7</h4> 7/7 pts</div>
              <span>Graded Dec 30, 2026</span>
            </div>"""

        cfg = settings()
        views = {
            "past": "",  # populated below with a paginated response
            "upcoming": card(4, "Jan 20, 3:05 PM") + card(5, "Feb 1, 1:45 PM"),
            "overdue": card(6, "Dec 18, 9:50 AM"),
        }
        with sync_playwright() as pw:
            if not Path(pw.chromium.executable_path).is_file():
                if os.environ.get("GRADE_REQUIRE_BROWSER_TEST") == "1":
                    self.fail("Chromium is required for release fixture test")
                self.skipTest("Playwright Chromium not installed")
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                def serve(route):
                    view = parse_qs(urlsplit(route.request.url).query)["view"][0]
                    route.fulfill(content_type="text/html",
                        body=f'<a href="/student/profile" aria-label="{cfg.student_name}">Profile</a>'
                             '<h1>Tasks &amp; Deadlines Overview</h1>' + views[view])
                page.route(cfg.school + "/student/tasks_and_deadlines?*", serve)
                # Hidden templates already count as DOM nodes. Append instead,
                # mirroring the real Show More response.
                views["past"] = card(1, "Jan 12, 5:00 PM") + (
                    """<button onclick="this.insertAdjacentHTML('beforebegin', document.querySelector('template').innerHTML); this.remove()">Show More</button>"""
                    '<template>' + card(2, "Dec 18, 5:00 PM") + card(3, "Sep 2, 10:20 AM") + '</template>')
                rows = collect(page, cfg, today=date(2027, 1, 19))
                self.assertEqual({r["id"].rsplit("/", 1)[1] for r in rows if r["upcoming"]}, {"4", "5"})
                self.assertEqual({r["id"].rsplit("/", 1)[1]:r["due_date"] for r in rows}, {
                    "1":"2027-01-12", "2":"2026-12-18", "3":"2026-09-02",
                    "4":"2027-01-20", "5":"2027-02-01", "6":"2026-12-18",
                })
            finally:
                browser.close()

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
