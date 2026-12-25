"""Opt-in DPDash gradebook and assignment integration. No separate background service or shared keys."""
from __future__ import annotations

import json
import re
import time
import unicodedata
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler

from . import __version__
from .config import keychain_get
from .store import graded

BASE = "https://dpdash-api.madebysisu.workers.dev/api/v1"
SOURCE = "Grade Delivery"
USER_AGENT = f"GradeDelivery/{__version__} (+https://github.com/andreissu/grade-delivery)"
SCOPES = {"grades:write", "subjects:read", "grades:read"}
ASSIGNMENT_SCOPES = {"assignments:read", "assignments:write"}
ASSIGNMENT_SCOPE_HINT = "Enable Read assignments and Write assignments on your DPDash key."
DOCS = "https://dpdash.andreisisu.com/developers/"


class APIError(Exception):
    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Client:
    def __init__(self, token):
        if not re.fullmatch(r"dpd_[A-Za-z0-9_-]{43}", token):
            raise APIError("Invalid API key format.")
        self.token = token
        self.opener = build_opener(NoRedirect())
        self.last_request = 0.0

    def request(self, path, body=None, *, method=None):
        # Sequential requests, no redirect of the Bearer credential.
        for attempt in range(2):
            time.sleep(max(0, 1.05 - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            headers = {
                "Authorization": "Bearer " + self.token,
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            }
            if body is not None:
                headers["Content-Type"] = "application/json"
            req = Request(BASE + path, headers=headers, method=method,
                          data=json.dumps(body, allow_nan=False).encode() if body is not None else None)
            try:
                with self.opener.open(req, timeout=20) as response:
                    return json.load(response)
            except HTTPError as exc:
                if exc.code == 429 and attempt == 0:
                    try:
                        seconds = int(exc.headers.get("Retry-After", "60"))
                    except ValueError:
                        seconds = 60
                    if 0 <= seconds <= 120:
                        time.sleep(max(1, seconds))
                        continue
                # Extract only recognized error codes. Never log response bodies,
                # authorization headers or echoed account/credential values.
                reason = ""
                try:
                    data = json.loads(exc.read(8192))
                    if isinstance(data, dict):
                        error = data.get("error")
                        code = error.get("code") if isinstance(error, dict) else None
                        if data.get("cloudflare_error") is True and data.get("error_code") == 1010:
                            reason = " Cloudflare blocked the app's client signature (Error 1010). Contact the DPDash administrator."
                        elif code == "insufficient_scope":
                            reason = " " + ASSIGNMENT_SCOPE_HINT if path.startswith("/assignments") else " Enable Add grades, Read subjects and Read grades on your API key."
                        elif code == "too_many_pending_changes":
                            reason = " Open DPDash to apply pending changes before retrying."
                        elif code in ("invalid_api_key", "revoked_api_key", "missing_api_key"):
                            reason = " Check that the DPDash key is active and correctly copied."
                        elif code == "https_required":
                            reason = " The server requires HTTPS."
                except (ValueError, OSError):
                    pass
                endpoint = path.split("?", 1)[0]
                raise APIError(f"DPDash {endpoint} returned HTTP {exc.code}.{reason}", exc.code) from None
            except (URLError, OSError, ValueError):
                raise APIError("DPDash connection or response failed; retry on a later check.") from None

    def account(self, *, assignments=False, boundaries=False):
        info = self.request("/me")
        if not SCOPES <= set(info["key"]["scopes"]):
            raise APIError("Enable Add grades, Read subjects and Read grades on your DPDash key.")
        if assignments and not ASSIGNMENT_SCOPES <= set(info["key"]["scopes"]):
            raise APIError(ASSIGNMENT_SCOPE_HINT)
        if boundaries and "subjects:write" not in set(info["key"]["scopes"]):
            raise APIError("Enable Change subjects on your DPDash API key.")
        return info["user"]["username"]

    def register_connection(self, connected):
        """Cosmetic registration only; no device identity or grade payload."""
        if type(connected) is not bool:
            raise ValueError("Invalid DPDash connection marker.")
        result = self.request("/integrations/grade-delivery", {"connected": connected})
        if not isinstance(result, dict) or result.get("registered") is not connected or type(result.get("connected")) is not bool:
            raise APIError("Unexpected DPDash connection acknowledgement.")
        return True

    def subjects(self):
        return self.request("/subjects")["subjects"]

    def grades(self):
        rows = []
        while True:
            page = self.request(f"/grades?limit=500&offset={len(rows)}")
            chunk = page["grades"]
            rows.extend(chunk)
            if len(rows) >= page["total"]:
                return rows
            if not chunk:
                raise APIError("Incomplete DPDash grade list; no import attempted.")

    def assignments(self):
        rows = []
        ids = set()
        while True:
            page = self.request(f"/assignments?limit=500&offset={len(rows)}")
            chunk, total = page.get("assignments"), page.get("total")
            if (not isinstance(chunk, list) or type(total) is not int or total < 0
                    or any(not isinstance(item, dict) or not isinstance(item.get("id"), str)
                           or not item["id"] for item in chunk)):
                raise APIError("Unexpected DPDash assignment list; no assignment import attempted.")
            for item in chunk:
                if item["id"] in ids:
                    raise APIError("Inconsistent DPDash assignment list; no assignment import attempted.")
                ids.add(item["id"])
            rows.extend(chunk)
            if len(rows) == total:
                return rows
            if not chunk or len(rows) > total:
                raise APIError("Incomplete DPDash assignment list; no assignment import attempted.")

    def add_assignment(self, payload):
        result = self.request("/assignments", payload)
        if isinstance(result, dict) and isinstance(result.get("duplicate"), bool):
            if result["duplicate"] and result.get("status") == "deleted_by_user":
                return result
            if isinstance(result.get("assignment"), dict) and result["assignment"].get("id"):
                if result["duplicate"] or (isinstance(result.get("change"), dict)
                                           and result["change"].get("status") == "pending"):
                    return result
        raise APIError("Unexpected DPDash assignment acknowledgement; retry safely later.")

    def add(self, payload):
        result = self.request("/grades", payload)
        if not isinstance(result.get("duplicate"), bool) or not isinstance(result.get("grade"), dict):
            raise APIError("Unexpected DPDash acknowledgement; retry safely later.")
        return result


def norm(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return " ".join(re.findall(r"\w+", value))


def subject_name(value):
    return norm(re.sub(r"\b(?:HL|SL|IBDP|DP[12]?|IB)\b", "", value, flags=re.I))


def find_subject(row, subjects, mapping):
    explicit = mapping.get(row["subject"])
    if explicit:
        return next((s for s in subjects if s["id"] == explicit), None)
    name = subject_name(row["subject"])
    level_match = re.search(r"\b(HL|SL)\b", row["subject"], re.I)
    level = row.get("level") or (level_match[1] if level_match else None)
    if name in ("tok", "theory of knowledge"):
        return next((s for s in subjects if s["id"] == "tok"), None)
    matches = [s for s in subjects if s.get("section") != "tok"
               and name == subject_name(s["name"])
               and (not level or norm(s.get("level")) == norm(level))]
    return matches[0] if len(matches) == 1 else None


def external_id(row):
    # ManageBac assignment URLs contain the stable core-task identifier.
    return "managebac-assessment-" + row["id"].rsplit("/", 1)[-1]


def make_payload(row, subject):
    due = row.get("due_date")
    try:
        parsed = date.fromisoformat(due or "")
        if not 2000 <= parsed.year <= 2100 or parsed.isoformat() != due:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("No verified assignment due date.") from None
    title = " ".join(row["title"].split())[:120]
    payload = dict(subject_id=subject["id"], title=title, date=due,
                   source=SOURCE, external_id=external_id(row))
    mark, maximum = row.get("mark"), row.get("maximum")
    ib = row.get("ib")
    is_tok = subject["id"] == "tok"
    if mark is not None and maximum is not None and 0 <= mark <= maximum <= 100000 and maximum > 0:
        payload.update(score=mark, max_score=maximum)
    elif is_tok and re.fullmatch(r"[A-F][+-]?", str(ib or "")):
        pass
    else:
        raise ValueError("No DPDash-compatible marks (IB-only grades need marks).")
    if is_tok and re.fullmatch(r"[A-F][+-]?", str(ib or "")):
        payload["grade"] = ib
    elif not is_tok and str(ib) in "1234567" and len(str(ib)) == 1:
        payload["grade"] = int(ib)
    # Respect a matching category; otherwise the documented account default.
    kinds = {norm(x) for x in row.get("kind", "").split("·")}
    matches = [c for c in subject.get("categories", []) if
               norm(c["id"]) in kinds or norm(c["label"]) in kinds]
    if len(matches) == 1:
        payload["category"] = matches[0]["id"]
    return payload


def matching_existing(payload, existing):
    for grade in existing:
        if norm(grade.get("source")) == norm(SOURCE) and grade.get("external_id") == payload["external_id"]:
            return "already imported"
    conflict = False
    # Manual or third-party entries lack our external id. Same title, subject,
    # date and marks are a safe match; a conflicting date/score needs review.
    for grade in existing:
        if grade.get("subject_id") != payload["subject_id"] or norm(grade.get("title")) != norm(payload["title"]):
            continue
        if grade.get("external_id") and norm(grade.get("source")) == norm(SOURCE):
            continue
        same_marks = (grade.get("score"), grade.get("max_score")) == (payload.get("score"), payload.get("max_score"))
        if same_marks and grade.get("date") == payload["date"] and (
                "grade" not in payload or grade.get("grade") in (None, payload["grade"])):
            return "already in gradebook"
        conflict = True
    return "possible existing grade; review in DPDash" if conflict else None


def sync(store, client, account, mapping, notify=print):
    if client.account() != account:
        raise APIError("DPDash account changed. Reconnect before sending grades.")
    subjects = client.subjects()
    existing = client.grades()  # fail before writes if reading grades fails
    counts = dict(added=0, existing=0, skipped=0, unmapped=0)
    rows = [store.unpack(v) for (v,) in store.db.execute("SELECT v FROM tasks")]
    # Always consider the whole current local history, not just email changes.
    for row in sorted(rows, key=lambda r: (r.get("due_date") or "9999", r["id"])):
        if not graded(row):
            continue
        if any(norm(g.get("source")) == norm(SOURCE) and g.get("external_id") == external_id(row) for g in existing):
            counts["existing"] += 1
            continue
        subject = find_subject(row, subjects, mapping)
        if subject is None:
            # Unmapped school subjects are outside the connected gradebook,
            # not a failed sync. Keep them available locally and never guess.
            counts["unmapped"] += 1
            continue
        try:
            payload = make_payload(row, subject)
        except ValueError as exc:
            counts["skipped"] += 1
            notify(f"DPDash skipped {row['subject']} | {row['title']}: {exc}")
            continue
        duplicate = matching_existing(payload, existing)
        if duplicate:
            if duplicate.startswith("possible"):
                counts["skipped"] += 1
                notify(f"DPDash skipped {row['subject']} | {row['title']}: {duplicate}")
            else:
                counts["existing"] += 1
            continue
        result = client.add(payload)
        counts["existing" if result["duplicate"] else "added"] += 1
        existing.append(result["grade"])
    notify(f"DPDash: {counts['added']} added, {counts['existing']} already present, "
           f"{counts['unmapped']} ignored (unmapped subjects), {counts['skipped']} skipped for review.")
    return counts


def assignment_payload(row, subject, today):
    due = row.get("due_date")
    try:
        parsed = date.fromisoformat(due or "")
        if parsed.isoformat() != due or not today <= parsed or not 2000 <= parsed.year <= 2100:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("No verified upcoming deadline.") from None
    title = " ".join(row["title"].split())
    if (not 1 <= len(title) <= 120 or re.search(r'[<>"`]|&(?:#\w+|[A-Za-z]+);', title)
            or any(unicodedata.category(c) == "Cc" for c in title)):
        raise ValueError("Title is unsupported by the DPDash API.")
    # Use only an exact, supported task type. The API defaults to homework.
    types = {"quiz", "test", "mock", "homework", "project", "essay", "presentation"}
    if subject["id"] == "tok":
        types = {"tok-essay", "tok-exhibition", "draft", "presentation", "homework", "reflection"}
    elif subject["id"] == "ee":
        types = {"draft", "research", "reflection", "homework"}
    elif subject["id"] == "cas":
        types = {"cas-experience", "cas-project", "reflection", "homework"}
    kinds = {norm(x) for x in row.get("kind", "").split("·")}
    matches = {t for t in types if norm(t) in kinds}
    payload = dict(subject_id=subject["id"], title=title, due=due,
                   source=SOURCE, external_id=external_id(row))
    if len(matches) == 1:
        payload["type"] = matches.pop()
    return payload


def matching_assignment(payload, existing):
    # Never patch/delete an existing record, even if its deadline changed.
    for item in existing:
        if (str(item.get("source") or "").casefold() == SOURCE.casefold()
                and item.get("external_id") == payload["external_id"]):
            return "existing" if item.get("due") == payload["due"] else "conflict"
    matches = [item for item in existing if item.get("subject_id") == payload["subject_id"]
               and norm(item.get("title")) == norm(payload["title"])]
    # Distinct known ManageBac IDs identify distinct assignments; manual or
    # other-source title matches are not safe to duplicate if the date differs.
    matches = [item for item in matches if not (str(item.get("source") or "").casefold() == SOURCE.casefold()
                                               and item.get("external_id"))]
    if any(item.get("due") == payload["due"] for item in matches):
        return "existing"
    return "conflict" if matches else None


def sync_assignments(rows, client, account, mapping, notify=print, *, today=None):
    if client.account(assignments=True) != account:
        raise APIError("DPDash account changed. Reconnect before sending assignments.")
    today = today or date.today()
    subjects = client.subjects()
    existing = client.assignments()
    counts = dict(added=0, existing=0, skipped=0, unmapped=0, uncertain=0)
    for row in sorted(rows, key=lambda r: (r.get("due_date") or "9999", r["id"])):
        if not row.get("upcoming") or graded(row) or row.get("status") == "Submitted":
            continue
        # Upcoming and visibly ungraded, excluding explicit submissions.
        # Unassessed tasks may need the student to mark them done in DPDash.
        if row.get("status") not in {"Pending", "Submit Coursework", "Not Assessed Yet"}:
            counts["uncertain"] += 1
            continue
        subject = find_subject(row, subjects, mapping)
        if subject is None:
            counts["unmapped"] += 1
            continue
        try:
            payload = assignment_payload(row, subject, today)
        except ValueError as exc:
            counts["skipped"] += 1
            notify(f"DPDash assignment skipped {row['subject']} | {row['title']}: {exc}")
            continue
        match = matching_assignment(payload, existing)
        if match == "conflict":
            counts["skipped"] += 1
            notify(f"DPDash assignment skipped {row['subject']} | {row['title']}: possible existing assignment or changed deadline; review in DPDash.")
        elif match == "existing":
            counts["existing"] += 1
        else:
            result = client.add_assignment(payload)
            counts["existing" if result["duplicate"] else "added"] += 1
            if isinstance(result.get("assignment"), dict):
                existing.append(result["assignment"])
    notify(f"DPDash assignments: {counts['added']} accepted, {counts['existing']} already present or deleted by you, "
           f"{counts['unmapped']} ignored (unmapped subjects), {counts['skipped']} skipped for review, "
           f"{counts['uncertain']} with unsupported status. Open DPDash to apply pending changes.")
    return counts


def configured_sync(store, settings, notify=print, *, current_rows=None):
    config = store.get("dpdash")
    if not config or not config.get("enabled"):
        return True
    try:
        client = Client(keychain_get(settings.installation_id, "dpdash-api-key"))
        counts = sync(store, client, config["account"], config.get("mapping", {}), notify)
        assignment_ok = True
        if config.get("assignments_enabled") and current_rows is not None:
            pending_removals = store.get("confirm", {})
            candidates = [r for r in current_rows if r["id"] not in pending_removals]
            assignments = sync_assignments(candidates, client, config["account"], config.get("mapping", {}), notify)
            assignment_ok = not assignments["skipped"]
        # Register existing installations on the next successful check. This
        # cosmetic operation never changes collection, mail or sync results.
        if not config.get("connection_registered"):
            try:
                if client.register_connection(True) is True:
                    with store.db:
                        store.put("dpdash", dict(config, connection_registered=True))
            except APIError as exc:
                if exc.status != 404:
                    notify("DPDash connection marker unavailable; grade and assignment sync are unaffected.")
        return not counts["skipped"] and assignment_ok
    except APIError as exc:
        notify(f"DPDash sync failed: {exc} Grades remain saved locally; retry on next check.")
    except Exception as exc:
        notify(f"DPDash sync failed: {type(exc).__name__}. Grades remain saved locally; retry on next check.")
    return False
