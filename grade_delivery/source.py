"""Read visible ManageBac student task tiles using ordinary browser navigation."""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout
from .config import Settings, private_directory


class Expired(Exception):
    """The account or student identity could not be verified."""


class Incomplete(Exception):
    """An unfamiliar or incomplete page; do not alter the stored snapshot."""


class Limited(Exception):
    """A server rate limit; respect Retry-After."""


def parse_score(raw: str, heading: str | None = None, *, tok=False):
    if raw == "N/A" and heading is None:
        return None, None, None
    criteria = None
    if "Local Points:" in raw:
        rubric, raw = raw.split("Local Points:", 1)
        parts = re.findall(r"(\S+)\s+(\d+/\d+)", rubric)
        criteria = dict(parts)
        if not parts or len(criteria) != len(parts) or " ".join(k + " " + v for k, v in parts) != rubric.strip():
            raise Incomplete("Unknown rubric format")
        raw = raw.strip() + " pts"
    ib = heading if not criteria else None
    if ib and not re.fullmatch(r"[1-7]|[A-F][+-]?" if tok else r"[1-7]", ib):
        raise Incomplete("Unknown grade heading")
    if ib and not raw.startswith(ib):
        raise Incomplete("Grade heading does not match score")
    body = raw[len(ib):].strip() if ib else raw
    pts = re.fullmatch(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*pts?", body)
    if not pts and not (ib and not body) and raw not in (
        "Not Assessed Yet", "Submitted", "Pending", "Overdue", "Submit Coursework", "Unknown"
    ):
        raise Incomplete("Unknown score format")
    return ib, pts, criteria


def parse_due_date(candidates):
    """Accept explicit calendar dates only; never substitute today or a graded date."""
    dates = set()
    for candidate in candidates:
        text = " ".join(candidate.split())
        patterns = [
            (r"\b\d{4}-\d{2}-\d{2}\b|\b\d{4}-\d{2}-\d{2}(?=T)", "%Y-%m-%d"),
            (r"\b\d{1,2} [A-Za-z]{3,9} \d{4}\b", "%d %B %Y"),
            (r"\b\d{1,2} [A-Za-z]{3} \d{4}\b", "%d %b %Y"),
            (r"\b[A-Za-z]{3,9} \d{1,2},? \d{4}\b", "%B %d %Y"),
            (r"\b[A-Za-z]{3} \d{1,2},? \d{4}\b", "%b %d %Y"),
            (r"\b\d{1,2}/\d{1,2}/\d{4}\b", "%d/%m/%Y"),
        ]
        for pattern, fmt in patterns:
            for match in re.findall(pattern, text):
                try:
                    parsed = datetime.strptime(match.replace(",", ""), fmt).date()
                    if 2000 <= parsed.year <= 2100:
                        dates.add(parsed.isoformat())
                except ValueError:
                    pass
    return next(iter(dates)) if len(dates) == 1 else None


def tile_due_date(tile):
    # Prefer machine-readable due-date attributes, then explicitly labelled
    # deadline text. Do not use generic timestamps from comments or marks.
    candidates = tile.evaluate(r"""el => {
        const out = [];
        for (const node of [el, ...el.querySelectorAll('[data-due-date], [data-deadline], [class*="due-date"], [class*="due_date"], [class*="deadline"], [aria-label], time')]) {
            for (const key of ['data-due-date', 'data-deadline']) {
                if (node.hasAttribute(key)) out.push(node.getAttribute(key));
            }
            const label = node.getAttribute('aria-label') || '';
            const cls = typeof node.className === 'string' ? node.className : '';
            if (/\b(?:due|deadline)\b/i.test(label) || /due[-_]date|deadline/i.test(cls)) {
                out.push(label, node.innerText || '', node.getAttribute('datetime') || '');
                for (const t of node.querySelectorAll('time[datetime]')) out.push(t.getAttribute('datetime'));
            }
        }
        for (const line of (el.innerText || '').split(/\n/)) {
            if (/^\s*(?:due(?: date)?|deadline)\s*[:–-]?\s+/i.test(line)) out.push(line);
        }
        const lines = (el.innerText || '').split(/\n/).map(x=>x.trim()).filter(Boolean);
        for (let i=0; i<lines.length-1; i++) {
            if (/^(?:due(?: date)?|deadline)[: ]*$/i.test(lines[i])) out.push(lines[i+1]);
        }
        return out;
    }""")
    return parse_due_date(candidates)


# ManageBac's overview and task-detail date badges can omit the year.
# The student calendar renders the full ISO date on each day cell, with
# ordinary links to the exact same class/core_task identifiers.
CALENDAR_DAY = "td.fc-daygrid-day[data-date]"
CALENDAR_TASK = 'a.fc-event-start.fc-event-end[href*="/core_tasks/"]'
TASK_PATH = re.compile(r"/student/classes/\d+/core_tasks/\d+")


def merge_calendar_dates(entries, wanted, found):
    """Collect exact assignment IDs and valid full dates, retaining conflicts."""
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        path, value = entry
        if path not in wanted or not TASK_PATH.fullmatch(path):
            continue
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            continue
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            continue
        if 2000 <= parsed.year <= 2100:
            found.setdefault(path, set()).add(value)


def calendar_entries(page):
    """Read the rendered calendar only, not private calendar feeds or APIs."""
    entries = page.locator(CALENDAR_DAY).evaluate_all(r"""cells => cells.flatMap(cell =>
        [...cell.querySelectorAll('a.fc-event-start.fc-event-end[href*="/core_tasks/"]')]
          .filter(a => a.origin === location.origin)
          .map(a => [a.pathname, cell.dataset.date]))""")
    # FullCalendar may collapse busy days into a +N more popover.
    for day in page.locator(CALENDAR_DAY).all():
        more = day.locator(".fc-more-link")
        if not more.count() or not more.first.is_visible():
            continue
        value = day.get_attribute("data-date")
        more.first.click(timeout=5000)
        popover = page.locator(".fc-more-popover")
        try:
            popover.wait_for(state="visible", timeout=5000)
            links = popover.locator(CALENDAR_TASK).evaluate_all(
                "els => els.filter(a => a.origin === location.origin).map(a => a.pathname)")
            entries.extend((path, value) for path in links)
        finally:
            close = popover.locator(".fc-popover-close")
            if close.count() and close.first.is_visible():
                close.first.click(timeout=5000)
    return entries


def calendar_due_dates(page, settings, wanted, limits):
    """Resolve missing dates by exact ID across up to two years of calendar months."""
    if not wanted:
        return {}
    found = {}

    def ready():
        page.locator(CALENDAR_DAY).first.wait_for(timeout=15000)
        # Wait for asynchronous calendar event loading as well as day cells.
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except BrowserTimeout:
            pass
        if limits:
            raise Limited(limits[0])
        check_page(page, settings)

    def open_calendar():
        if limits:
            raise Limited(limits[0])
        response = page.goto(settings.school + "/student/calendar",
                             wait_until="domcontentloaded", timeout=30000)
        check_response(response)
        check_page(page, settings)
        month = page.get_by_role("button", name="Month", exact=True)
        if month.count() and "active" not in (month.get_attribute("class") or "").split():
            month.click(timeout=5000)
        ready()

    def scan():
        if limits:
            raise Limited(limits[0])
        merge_calendar_dates(calendar_entries(page), wanted, found)

    def move(direction):
        if limits:
            raise Limited(limits[0])
        first = page.locator(CALENDAR_DAY).first.get_attribute("data-date")
        page.get_by_role("link", name=direction + " Month", exact=True).click(timeout=8000)
        page.wait_for_function(
            """old => {
                const first = document.querySelector('td.fc-daygrid-day[data-date]');
                return first && first.dataset.date !== old;
            }""", arg=first, timeout=15000)
        ready()

    try:
        open_calendar()
        scan()
        for _ in range(24):
            if wanted <= found.keys():
                break
            move("Previous")
            scan()
        # A teacher can assess work before its deadline. Check the next
        # three months if any IDs remain absent from the historical calendar.
        if not wanted <= found.keys():
            open_calendar()
            for _ in range(3):
                if wanted <= found.keys():
                    break
                move("Next")
                scan()
    except (BrowserTimeout, Incomplete, ConnectionError):
        # A calendar layout failure must not prevent ordinary grade emails.
        print("Calendar unavailable or incomplete; trying remaining task details.", flush=True)
    return {path: next(iter(values)) for path, values in found.items() if len(values) == 1}


def parse_tile(tile, root):
    link = tile.locator(".f-tile__title-link")
    path = link.evaluate("a=>a.pathname")
    match = re.fullmatch(r"/student/classes/(\d+)/core_tasks/(\d+)", path)
    if not match:
        raise Incomplete("Unknown task link")
    subject = tile.locator(f'a[href$="/student/classes/{match[1]}"]').first.inner_text().strip()
    level = re.search(r"\b(HL|SL)\b", subject)
    score = tile.locator(".f-task-score")
    raw = " ".join(score.inner_text().split()) if score.count() else "Unknown"
    h = score.locator("h4")
    tok = bool(re.search(r"\bTOK\b|Theory of Knowledge", subject, re.I))
    ib, pts, criteria = parse_score(raw, h.inner_text().strip() if h.count() else None, tok=tok)
    footer = tile.locator(".f-tile__footer")
    note = None
    if footer.count():
        label = footer.locator("h6")
        if label.count() != 1 or label.inner_text().strip() != "Comment":
            raise Incomplete("Unknown task footer")
        note = footer.inner_text().strip().removeprefix("Comment").strip()
        if not note:
            raise Incomplete("Empty comment")
    return dict(id=path, title=link.inner_text().strip(), subject=subject,
                level=level[1] if level else None,
                kind=" · ".join(tile.locator(".badge-label").all_inner_texts()), url=root + path,
                mark=float(pts[1]) if pts else None, maximum=float(pts[2]) if pts else None,
                ib=ib, feedback=note, criteria=criteria, status=raw, due_date=tile_due_date(tile))


def check_page(page, settings: Settings):
    if not page.url.startswith(settings.school + "/student/"):
        raise Expired("Not in the expected school student area")
    owner = page.locator('a[href="/student/profile"][aria-label]').evaluate_all(
        "els=>els.map(e=>e.getAttribute('aria-label'))")
    if not any(" ".join(settings.student_name.split()).casefold() == " ".join(n.split()).casefold() for n in owner):
        raise Expired("Student profile name could not be verified")


def check_response(response):
    if response is None:
        raise Incomplete("No navigation response")
    if response.status == 429:
        raise Limited(response.headers.get("retry-after", ""))
    if response.status in (401, 403):
        raise Expired("Access denied")
    if not response.ok:
        raise ConnectionError("Task page unavailable")


def collect(page, settings: Settings, limits: list[str] | None = None):
    found = {}
    for view in ("past", "upcoming", "overdue"):
        if limits:
            raise Limited(limits[0])
        response = page.goto(settings.school + "/student/tasks_and_deadlines?view=" + view,
                             wait_until="domcontentloaded", timeout=45000)
        check_response(response)
        check_page(page, settings)
        page.get_by_role("heading", name="Tasks & Deadlines Overview").wait_for(timeout=15000)
        tiles = page.locator(".f-task-tile")
        more = page.get_by_text("Show More", exact=True)
        for _ in range(50):
            if limits:
                raise Limited(limits[0])
            if not more.is_visible():
                break
            before = tiles.count()
            more.click(timeout=8000)
            tiles.nth(before).wait_for(timeout=15000)
            page.wait_for_function("""()=>![...document.querySelectorAll('a')].some(a=>a.innerText.trim()==='Show More' && (a.classList.contains('disabled') || a.getAttribute('aria-disabled')==='true'))""", timeout=12000)
        else:
            raise Incomplete("Pagination limit reached")
        if not tiles.count() and (view == "past" or not page.get_by_text(
                re.compile(r"No (?:upcoming |overdue )?(?:tasks|deadlines)", re.I)).count()):
            raise Incomplete("Missing task tiles")
        for tile in tiles.all():
            if not tile.locator('.f-tile__title-link[href*="/core_tasks/"]').count():
                if tile.locator(".f-task-score h4").count():
                    raise Incomplete("Unsupported graded task type")
                continue
            row = parse_tile(tile, settings.school)
            if row["id"] in found:
                previous = found[row["id"]]
                if not row.get("due_date"):
                    row["due_date"] = previous.get("due_date")
                if not previous.get("due_date"):
                    previous["due_date"] = row.get("due_date")
                if previous != row:
                    raise Incomplete("Inconsistent task snapshot")
            found[row["id"]] = row
    if not found:
        raise Incomplete("No class tasks found")
    return list(found.values())


def is_login_page(url: str, school: str) -> bool:
    page = urlsplit(url)
    origin = urlsplit(school)
    return (page.scheme, page.netloc) == (origin.scheme, origin.netloc) and (
        page.path == "/login" or page.path.startswith("/login/"))


def fetch(settings: Settings, profile: Path, *, backfill_dates=False, known_dates=None,
          historical_ids=(), recovered_dates=None):
    # Keep one consistent browser mode and profile across checks.
    # Headless session reuse is not reliable on all school deployments.
    profile = private_directory(profile)
    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            str(profile), headless=False, chromium_sandbox=True, locale="en-GB")
        limits = []
        root_host = urlsplit(settings.school).hostname
        def observe(response):
            if response.status == 429 and urlsplit(response.url).hostname == root_host:
                limits.append(response.headers.get("retry-after", ""))
        context.on("response", observe)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            response = page.goto(settings.school + "/student/tasks_and_deadlines",
                                 wait_until="domcontentloaded", timeout=45000)
            check_response(response)
            if is_login_page(page.url, settings.school):
                print("Sign in normally in the browser. The check will continue once you return to your school.", flush=True)
                page.wait_for_url(settings.school + "/student/**", timeout=300000)
            check_page(page, settings)
            print("Student session verified. You can minimise the browser while grades are retrieved.", flush=True)
            rows = collect(page, settings, limits)
            if backfill_dates:
                for row in rows:
                    if not row.get("due_date"):
                        row["due_date"] = (known_dates or {}).get(row["id"])
                missing = {r["id"] for r in rows if not r.get("due_date")
                           and any(r.get(k) is not None for k in ("mark", "ib", "criteria"))}
                unseen = set(historical_ids) - {r["id"] for r in rows}
                wanted = missing | unseen
                if wanted:
                    print(f"Looking up {len(wanted)} missing deadlines in the ManageBac calendar…", flush=True)
                    dates = calendar_due_dates(page, settings, wanted, limits)
                    if recovered_dates is not None:
                        recovered_dates.update({key: value for key, value in dates.items() if key in unseen})
                    for row in rows:
                        if row["id"] in dates:
                            row["due_date"] = dates[row["id"]]
                    print(f"Calendar verified {len(dates)} of {len(wanted)} missing deadlines.", flush=True)
                # Fallback for another layout that provides an explicitly
                # labelled full due date on the assignment detail page.
                for row in rows:
                    if limits:
                        raise Limited(limits[0])
                    if row.get("due_date") or row["id"] not in missing:
                        continue
                    try:
                        response = page.goto(row["url"], wait_until="domcontentloaded", timeout=20000)
                        check_response(response)
                        check_page(page, settings)
                        row["due_date"] = tile_due_date(page.locator("body"))
                    except (BrowserTimeout, Incomplete, ConnectionError):
                        continue
            return rows
        finally:
            context.close()
            if limits:
                raise Limited(limits[0])

