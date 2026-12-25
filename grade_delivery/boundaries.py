"""Explicit, reviewed percentage-boundary imports; never infer scales from grades."""
from __future__ import annotations
import math
import re
from urllib.parse import quote
from .dpdash import Client, APIError
from .config import keychain_get
from .settings_service import integration_store

KEYS = {str(n) for n in range(1, 8)}


def validate(values):
    if not isinstance(values, dict) or set(values) != KEYS:
        raise ValueError("Provide all seven minimum percentages (grades 1–7).")
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 100 for v in values.values()):
        raise ValueError("Each minimum must be a percentage from 0 to 100.")
    if any(values[str(n)] <= values[str(n-1)] for n in range(2, 8)):
        raise ValueError("Minimum percentages must strictly increase from grade 1 to 7.")
    return {str(n): values[str(n)] for n in range(1, 8)}


def parse(text):
    """Seven explicitly ordered values, or seven labelled CSV/tab-separated rows."""
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    def number(s):
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?%?", s.strip()):
            raise ValueError("Enter minimum percentages only, not ranges or raw marks.")
        return float(s.strip().rstrip("%"))
    if len(lines) == 7 and all(re.fullmatch(r"[1-7]\s*[,\t:]\s*[^,\t:]+", line) for line in lines):
        values = {}
        for line in lines:
            grade, value = re.split(r"[,\t:]", line)
            if grade.strip() in values:
                raise ValueError("Duplicate grade label.")
            values[grade.strip()] = number(value)
    else:
        vals = re.split(r"[,\s]+", text.strip())
        if len(vals) != 7:
            raise ValueError("Paste seven percentages in order from grade 1 to grade 7.")
        values = {str(n): number(v) for n, v in enumerate(vals, 1)}
    return validate(values)


def _client(settings, config):
    if not config.get("enabled"):
        raise ValueError("Connect DPDash first.")
    client = Client(keychain_get(settings.installation_id, "dpdash-api-key"))
    if client.account(boundaries=True) != config.get("account"):
        raise APIError("DPDash account changed. Reconnect before importing boundaries.")
    return client


def subjects(home):
    with integration_store(home) as (settings, store):
        config = store.get("dpdash", {}) or {}
        rows = _client(settings, config).subjects()
        return [s for s in rows if s.get("id") != "tok" and s.get("section") != "tok" and s.get("boundaries") is not None]


def preview(home, selected, new):
    new = validate(new)
    with integration_store(home) as (settings, store):
        config = store.get("dpdash", {}) or {}
        rows = _client(settings, config).subjects()
        s = next((s for s in rows if s["id"] == selected["id"] and s.get("section") != "tok" and s["id"] != "tok"), None)
        if not s or (s["name"], s.get("level")) != (selected["name"], selected.get("level")):
            raise ValueError("Subject changed. Reload the subject list.")
        return dict(account=config["account"], id=s["id"], name=s["name"], level=s.get("level"), old=validate(s["boundaries"]), new=new)


def apply(home, reviewed):
    with integration_store(home) as (settings, store):
        config = store.get("dpdash", {}) or {}
        if config.get("account") != reviewed["account"]:
            raise ValueError("Account changed. Preview again.")
        client = _client(settings, config)
        s = next((s for s in client.subjects() if s["id"] == reviewed["id"] and s["id"] != "tok" and s.get("section") != "tok"), None)
        new = validate(reviewed["new"])
        if not s or (s["name"], s.get("level")) != (reviewed["name"], reviewed["level"]):
            raise ValueError("Subject changed. Preview again.")
        current = validate(s["boundaries"])
        if current == new:
            return "These boundaries are already present. No change sent."
        if current != reviewed["old"]:
            raise ValueError("Boundaries changed since preview. Preview again.")
        result = client.request("/subjects/" + quote(s["id"], safe=""), {"boundaries": new}, method="PATCH")
        if not isinstance(result, dict) or not isinstance(result.get("subject"), dict) or result["subject"].get("id") != s["id"] or result["subject"].get("boundaries") != new or not isinstance(result.get("change"), dict) or result["change"].get("status") != "pending":
            raise APIError("Unexpected boundary acknowledgement. Open DPDash to review before retrying.")
        return "Boundaries queued. Open DPDash to apply the change."
