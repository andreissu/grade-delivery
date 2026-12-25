"""Opt-in single-purpose remote check control. No listener, daemon or grade payload."""
from __future__ import annotations
import fcntl
import re
from contextlib import contextmanager
from .config import private_directory, keychain_get
from .dpdash import Client, APIError
from .settings_service import integration_store

FLAG = "remote-enabled"
ENDPOINT = "/integrations/grade-delivery/remote"


def _client(settings, config):
    if not config.get("enabled"):
        raise ValueError("Connect DPDash first.")
    client = Client(keychain_get(settings.installation_id, "dpdash-api-key"))
    if client.account() != config.get("account"):
        raise APIError("DPDash account changed. Reconnect before remote checks.")
    return client


def pair(home):
    """Called under the form's run lock; the one-time code is never persisted."""
    with integration_store(home) as (settings, store):
        config = store.get("dpdash", {}) or {}
        client = _client(settings, config)
        client.register_connection(True)
        result = client.request(ENDPOINT, {"action": "pair"})
        if (not isinstance(result, dict) or result.get("account") != config["account"] or
                not re.fullmatch(r"gdp_[A-Za-z0-9_-]{43}", str(result.get("code", ""))) or
                result.get("expires_in") != 300):
            raise APIError("Unexpected pairing response; no remote checks enabled.")
        with store.db:
            store.put("dpdash", dict(config, remote_enabled=True, connection_registered=True))
        (private_directory(home) / FLAG).touch(mode=0o600)
        return result["code"]


def disable(home):
    """Always disable this Mac first, even during network or Keychain failure."""
    (home / FLAG).unlink(missing_ok=True)
    with integration_store(home) as (settings, store):
        config = store.get("dpdash", {}) or {}
        with store.db:
            store.put("dpdash", dict(config, remote_enabled=False))
        try:
            if config.get("enabled"):
                _client(settings, config).request(ENDPOINT, {"action": "disable"})
        except (APIError, ValueError, OSError, RuntimeError):
            return False
        return True


@contextmanager
def _locked(home):
    with (private_directory(home) / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def claim(home):
    if not (home / FLAG).is_file():
        return None
    with _locked(home), integration_store(home) as (settings, store):
        config = store.get("dpdash", {}) or {}
        if not config.get("remote_enabled"):
            return None
        result = _client(settings, config).request(ENDPOINT, {"action": "poll"})
        if not isinstance(result, dict) or result.get("account") != config["account"]:
            raise APIError("Unexpected remote check response.")
        ident = result.get("request_id")
        if ident is not None and (not isinstance(ident, str) or not re.fullmatch(r"gdc_[a-z0-9]{16}", ident)):
            raise APIError("Invalid remote request identifier.")
        return ident


def finish(home, ident, success):
    if not re.fullmatch(r"gdc_[a-z0-9]{16}", ident) or type(success) is not bool:
        raise ValueError("Invalid completion.")
    with _locked(home), integration_store(home) as (settings, store):
        config = store.get("dpdash", {}) or {}
        if not config.get("remote_enabled") or not (home / FLAG).is_file():
            return
        _client(settings, config).request(ENDPOINT, {"action": "finish", "request_id": ident, "success": success})
