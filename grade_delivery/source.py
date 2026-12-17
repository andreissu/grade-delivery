"""Read visible ManageBac student task tiles using ordinary browser navigation."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from .config import Settings, private_directory


class Expired(Exception):
    """The account or student identity could not be verified."""


class Incomplete(Exception):
    """An unfamiliar or incomplete page; do not alter the stored snapshot."""


class Limited(Exception):
    """A server rate limit; respect Retry-After."""


def parse_score(raw: str, heading: str | None = None):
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
    if ib and not re.fullmatch("[1-7]", ib):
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
    ib, pts, criteria = parse_score(raw, h.inner_text().strip() if h.count() else None)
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
                ib=ib, feedback=note, criteria=criteria, status=raw)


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
            if row["id"] in found and found[row["id"]] != row:
                raise Incomplete("Inconsistent task snapshot")
            found[row["id"]] = row
    if not found:
        raise Incomplete("No class tasks found")
    return list(found.values())


class SignInRequired(Exception):
    """Normal school sign-in is needed, not an access denial."""


def is_login_page(url: str, school: str) -> bool:
    page = urlsplit(url)
    origin = urlsplit(school)
    return (page.scheme, page.netloc) == (origin.scheme, origin.netloc) and (
        page.path == "/login" or page.path.startswith("/login/"))


def fetch(settings: Settings, profile: Path):
    profile = private_directory(profile)
    with sync_playwright() as pw:
        def attempt(headless):
            context = pw.chromium.launch_persistent_context(
                str(profile), headless=headless, chromium_sandbox=True, locale="en-GB")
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
                    if headless:
                        raise SignInRequired()
                    print("Sign in normally in the browser. The check will continue once you return to your school.", flush=True)
                    page.wait_for_url(settings.school + "/student/**", timeout=300000)
                check_page(page, settings)
                return collect(page, settings, limits)
            finally:
                context.close()
                if limits:
                    raise Limited(limits[0])
        try:
            return attempt(True)
        except SignInRequired:
            print("Sign-in required; opening the browser.", flush=True)
            return attempt(False)
