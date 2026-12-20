"""Opt-in DPDash gradebook integration. No separate background service or shared keys."""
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

    def request(self, path, body=None):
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
            req = Request(BASE + path, headers=headers,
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
                            reason = " Enable Add grades, Read subjects and Read grades on your API key."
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

    def account(self):
        info = self.request("/me")
        if not SCOPES <= set(info["key"]["scopes"]):
            raise APIError("Enable Add grades, Read subjects and Read grades on your DPDash key.")
        return info["user"]["username"]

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
    counts = dict(added=0, existing=0, skipped=0)
    rows = [store.unpack(v) for (v,) in store.db.execute("SELECT v FROM tasks")]
    # Always consider the whole current local history, not just email changes.
    for row in sorted(rows, key=lambda r: (r.get("due_date") or "9999", r["id"])):
        if not graded(row):
            continue
        if any(norm(g.get("source")) == norm(SOURCE) and g.get("external_id") == external_id(row) for g in existing):
            counts["existing"] += 1
            continue
        subject = find_subject(row, subjects, mapping)
        try:
            if not subject:
                raise ValueError("Unmatched subject; use DPDash settings to map it.")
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
    notify(f"DPDash: {counts['added']} added, {counts['existing']} already present, {counts['skipped']} skipped.")
    return counts


def configured_sync(store, settings, notify=print):
    config = store.get("dpdash")
    if not config or not config.get("enabled"):
        return True
    try:
        client = Client(keychain_get(settings.installation_id, "dpdash-api-key"))
        counts = sync(store, client, config["account"], config.get("mapping", {}), notify)
        return not counts["skipped"]
    except APIError as exc:
        notify(f"DPDash sync failed: {exc} Grades remain saved locally; retry on next check.")
    except Exception as exc:
        notify(f"DPDash sync failed: {type(exc).__name__}. Grades remain saved locally; retry on next check.")
    return False
