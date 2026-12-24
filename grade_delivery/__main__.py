"""Single-check CLI shared by the desktop and macOS launchers."""
from __future__ import annotations

import argparse
import fcntl
import os
import sys
import time
import uuid
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from . import __version__
from .config import DEFAULT_HOME, configure, load_settings, private_directory, keychain_get
from .source import fetch, Limited, Expired, Incomplete
from .store import Store, graded
from .mailer import result, send, test_event, Uncertain


def retry_after(value):
    try:
        delay = int(value)
    except (ValueError, TypeError):
        try:
            delay = int(parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            delay = 3600
    return max(3600, delay)


def main():
    parser = argparse.ArgumentParser(description="Grade Delivery — private, local grade notifications")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_HOME)
    parser.add_argument("--scheduled", action="store_true", help="Check an existing session without waiting for sign-in")
    parser.add_argument("command", choices=("check", "configure", "test-email", "review"))
    args = parser.parse_args()
    if args.scheduled and args.command != "check":
        parser.error("--scheduled is only valid with check")
    if sys.platform != "darwin":
        print("The interactive launcher supports macOS only.", file=sys.stderr)
        return 1
    os.umask(0o077)
    home = private_directory(args.data_dir)
    with (home / "run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another Grade Delivery operation is running.", file=sys.stderr)
            return 1
        if args.command == "configure":
            configure(home)
            return 0
        if not (home / "settings.json").exists():
            print("Run Configure.command first.", file=sys.stderr)
            return 1
        settings = load_settings(home)
        password = keychain_get(settings.installation_id, "smtp-password")
        print(f"Sender: {settings.sender_name} <{settings.sender}>")
        if args.command == "test-email":
            try:
                send(settings, password, uuid.uuid4().hex, int(time.time()), [settings.recipient, test_event()])
            except Uncertain:
                print("Delivery uncertain. Check your inbox before sending another test.", file=sys.stderr)
                return 1
            print("SMTP accepted one fictional email. Confirm delivery in your inbox.")
            return 0
        key = keychain_get(settings.installation_id, "data-key")
        with Store(home / "state.sqlite", key, settings.school, settings.student_name) as store:
            if args.command == "review":
                items = store.review_items()
                if not items:
                    print("No messages need review.")
                    return 0
                for mid, when, status in items:
                    print(mid, datetime.fromtimestamp(when).astimezone(), status)
                print("Verify the provider's logs or inbox against the Message-ID before resolving.")
                mid = input("Enter message ID (blank to cancel): ").strip()
                if not mid:
                    return 0
                decision = input("Type DELIVERED or CONFIRMED-NOT-DELIVERED: ").strip()
                if decision not in ("DELIVERED", "CONFIRMED-NOT-DELIVERED"):
                    print("Cancelled; no change.")
                    return 0
                store.resolve(mid, decision == "DELIVERED")
                print("Review saved. Any approved retry occurs on a later check.")
                return 0
            cooldown = store.get("retry_after", 0)
            if cooldown > time.time():
                print("Rate limit cooldown until", datetime.fromtimestamp(cooldown).astimezone())
                return 1
            recovered_dates = {}
            try:
                integration = store.get("dpdash") or {}
                if integration.get("enabled"):
                    saved = [store.unpack(v) for (v,) in store.db.execute("SELECT v FROM tasks")]
                    known_dates = {r["id"]:r["due_date"] for r in saved if r.get("due_date")}
                    historical_ids = {r["id"] for r in saved if graded(r) and not r.get("due_date")}
                    rows = fetch(settings, home / "browser", backfill_dates=True, known_dates=known_dates,
                                 historical_ids=historical_ids, recovered_dates=recovered_dates,
                                 interactive=not args.scheduled)
                else:
                    rows = fetch(settings, home / "browser", interactive=not args.scheduled)
            except Limited as error:
                with store.db:
                    store.put("retry_after", int(time.time()) + retry_after(str(error)))
                print("Server rate limit received; future checks will respect the cooldown.")
                return 1
            first, changes = store.apply(rows, settings.recipient, recovered_dates=recovered_dates)
            print(f"\nRetrieved {len(rows)} assignments; {sum(graded(r) for r in rows)} graded.")
            if first:
                print("Baseline established. Historical grades do not trigger email alerts.")
            elif changes:
                print(f"{len(changes)} assessment updates:")
                for label, old, row in changes:
                    print(f"  {label} | {row['subject']} | {row['title']} | {result(row)}")
                    if old:
                        print("    Previously: " + result(old))
                    if row.get("feedback"):
                        print("    Feedback: " + row["feedback"])
            else:
                print("No changes since the previous successful check.")
            status = store.deliver(lambda mid, ts, payload: send(settings, password, mid, ts, payload))
            print("Mail queue:", status or "empty")
            if status.get("review"):
                print("Use Review Email.command to review uncertain deliveries.")
            if status.get("pending"):
                print("Definite failures remain queued for later checks, after retry cooldown.")
            from .dpdash import configured_sync
            sync_ok = configured_sync(store, settings, current_rows=rows)
            print("\nCurrent visible grades:")
            for row in sorted((r for r in rows if graded(r)), key=lambda r:(r["subject"],r["title"])):
                print(f"  {row['subject']} | {row['title']} | {result(row)}")
            print("\nPrivate history saved locally.")
            return 0 if sync_ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Expired, Incomplete) as error:
        print(f"Check stopped: {error}. Previous grade records have not been changed by this failed collection.", file=sys.stderr)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print("Cancelled.", file=sys.stderr)
        sys.exit(130)
    except Exception as error:
        # Do not print raw SMTP responses, browser URLs or credentials.
        print("Operation failed:", type(error).__name__, file=sys.stderr)
        if isinstance(error, TimeoutError):
            print("Check the SMTP hostname, port, network and VPN.", file=sys.stderr)
        elif isinstance(error, (ValueError, RuntimeError, PermissionError)):
            print("Check configuration, directory permissions and Keychain availability.", file=sys.stderr)
        sys.exit(1)

