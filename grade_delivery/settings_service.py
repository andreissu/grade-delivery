"""Shared form operations; each is called with the local run lock held."""
from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from .config import Settings, school_url, email_address, load_settings, keychain_get, keychain_save


def email_settings(values, provider, previous=None):
    """Validate form values without touching Keychain or disk."""
    school = school_url(values["school"])
    student = values["student_name"].strip()
    sender = email_address(values["sender"])
    if provider == "gmail":
        if sender.rsplit("@", 1)[1].lower() != "gmail.com":
            raise ValueError("Use a gmail.com address or select Custom SMTP.")
        host, port, user = "smtp.gmail.com", 465, sender
    elif provider == "custom":
        host = values["smtp_host"].strip()
        try:
            port = int(values["smtp_port"])
        except ValueError:
            raise ValueError("Choose port 465 or 587.") from None
        user = values["smtp_user"].strip()
    else:
        raise ValueError("Choose an email provider.")
    return Settings(previous.installation_id if previous else str(uuid.uuid4()),
                    school, student, host, port, user, sender,
                    values["sender_name"].strip(), email_address(values["recipient"]))


def test_saved_email(home):
    from .mailer import send, test_event, Uncertain
    settings = load_settings(home)
    try:
        send(settings, keychain_get(settings.installation_id, "smtp-password"),
             uuid.uuid4().hex, int(time.time()), [settings.recipient, test_event()])
    except Uncertain:
        return "Delivery uncertain. Check your inbox before sending another test."
    return "SMTP accepted one fictional email. Check your inbox."


@contextmanager
def integration_store(home):
    from .store import Store
    settings = load_settings(home)
    key = keychain_get(settings.installation_id, "data-key")
    with Store(home / "state.sqlite", key, settings.school, settings.student_name) as store:
        yield settings, store


def integration_status(home):
    with integration_store(home) as (_, store):
        return store.get("dpdash", {}) or {}


def verify_connection(home, token=None):
    """Read-only remote check; no key saved and no grades uploaded here."""
    from .dpdash import Client, APIError
    with integration_store(home) as (settings, store):
        prior = store.get("dpdash", {}) or {}
        if token is None:
            if not prior.get("enabled"):
                raise ValueError("Connect DPDash first.")
            token = keychain_get(settings.installation_id, "dpdash-api-key")
            client = Client(token)
            account = client.account()
            if account != prior.get("account"):
                raise APIError("DPDash account changed. Reconnect before sending grades.")
        else:
            client = Client(token)
            account = client.account()
        subjects = client.subjects()
        rows = [store.unpack(v) for (v,) in store.db.execute("SELECT v FROM tasks")]
        mapping = prior.get("mapping", {}) if prior.get("account") == account else {}
        unique = {r["subject"]: {"subject": r["subject"], "level": r.get("level")} for r in rows}
        return {"account": account, "subjects": subjects, "rows": list(unique.values()),
                "mapping": mapping, "prior": prior}


def enable_connection(home, token, verified):
    """Only called after explicit user confirmation of the verified account."""
    from .dpdash import Client, APIError
    with integration_store(home) as (settings, store):
        prior = store.get("dpdash", {}) or {}
        if prior != verified["prior"]:
            raise ValueError("Connection changed elsewhere. Verify the key again.")
        client = Client(token)
        if client.account() != verified["account"]:
            raise APIError("DPDash account changed. Verify the key again.")
        # Reconnecting never carries remote execution permission to a new key.
        (home / "remote-enabled").unlink(missing_ok=True)
        keychain_save(settings.installation_id, "dpdash-api-key", token)
        config = dict(enabled=True, account=verified["account"], mapping=verified["mapping"],
                      assignments_enabled=False, connection_registered=False, remote_enabled=False)
        with store.db:
            store.put("dpdash", config)
        try:
            if client.register_connection(True) is True:
                config["connection_registered"] = True
                with store.db:
                    store.put("dpdash", config)
        except APIError:
            # Older API versions or network failures must not break connection.
            pass
        return config


def disable_connection(home):
    from .dpdash import Client, APIError
    with integration_store(home) as (settings, store):
        prior = store.get("dpdash", {}) or {}
        (home / "remote-enabled").unlink(missing_ok=True)
        config = dict(prior, enabled=False, assignments_enabled=False, connection_registered=False, remote_enabled=False)
        # Local sync must stop even if DPDash is offline or the key was revoked.
        with store.db:
            store.put("dpdash", config)
        if prior.get("enabled"):
            try:
                client = Client(keychain_get(settings.installation_id, "dpdash-api-key"))
                if client.account() == prior.get("account"):
                    client.register_connection(False)
            except (APIError, ValueError, RuntimeError, OSError):
                pass  # The user can revoke the key in DPDash to clear its marker.
        return config


def set_assignment_sync(home, account, enabled):
    """Explicit assignment consent; enabling verifies the saved key read-only."""
    from .dpdash import Client, APIError
    with integration_store(home) as (settings, store):
        config = store.get("dpdash", {}) or {}
        if not config.get("enabled") or config.get("account") != account:
            raise ValueError("DPDash connection changed. Reconnect before changing assignment sync.")
        if enabled:
            client = Client(keychain_get(settings.installation_id, "dpdash-api-key"))
            if client.account(assignments=True) != account:
                raise APIError("DPDash account changed. Reconnect before sending assignments.")
        config = dict(config, assignments_enabled=bool(enabled))
        with store.db:
            store.put("dpdash", config)
        return config


def save_mapping(home, account, mapping, allowed_ids, names):
    with integration_store(home) as (_, store):
        config = store.get("dpdash", {}) or {}
        if not config.get("enabled") or config.get("account") != account:
            raise ValueError("DPDash connection changed. Refresh the subject list.")
        if not set(mapping).issubset(names) or not set(mapping.values()).issubset(allowed_ids):
            raise ValueError("Invalid subject mapping. Refresh the subject list.")
        existing = dict(config.get("mapping", {}))
        for name in names:
            existing.pop(name, None)
        existing.update(mapping)
        config = dict(config, mapping=existing)
        with store.db:
            store.put("dpdash", config)
        return config
