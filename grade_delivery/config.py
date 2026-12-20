"""macOS Keychain-backed, single-student local configuration."""
from __future__ import annotations

import getpass
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from dataclasses import asdict, dataclass
from email.headerregistry import Address
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet

SERVICE = "Grade Delivery"
DEFAULT_HOME = Path.home() / ".grade-delivery"


def private_directory(path: Path) -> Path:
    path = path.expanduser().absolute()
    if path.is_symlink():
        raise ValueError("The data directory cannot be a symbolic link.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.stat().st_mode & 0o077:
        raise PermissionError(f"Private directory required: {path} (chmod 700)")
    return path


def school_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.username or parsed.password or
        parsed.netloc.lower() != host or parsed.path not in ("", "/") or
        parsed.query or parsed.fragment or
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.managebac\.com", host)):
        raise ValueError("Enter the HTTPS school origin, e.g. https://school.managebac.com")
    return f"https://{host}"


def email_address(value: str) -> str:
    value = value.strip()
    if any(c in value for c in "\r\n\x00"):
        raise ValueError("Invalid email address")
    addr = Address(addr_spec=value)
    if not addr.username or not addr.domain or "." not in addr.domain:
        raise ValueError("Enter one complete email address.")
    return addr.addr_spec


@dataclass(frozen=True)
class Settings:
    installation_id: str
    school: str
    student_name: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    sender: str
    sender_name: str
    recipient: str

    def __post_init__(self):
        uuid.UUID(self.installation_id)
        if self.school != school_url(self.school):
            raise ValueError("Invalid school origin")
        for value in (self.student_name, self.smtp_user, self.sender_name):
            if not value.strip() or any(c in value for c in "\r\n\x00"):
                raise ValueError("Missing or invalid name/username")
        if self.smtp_port not in (465, 587):
            raise ValueError("Only secure SMTP ports 465 and 587 are supported")
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", self.smtp_host):
            raise ValueError("Enter only the SMTP hostname, without a scheme or port")
        for value in (self.sender, self.recipient):
            if email_address(value) != value:
                raise ValueError("Invalid email address")


def keychain_get(installation_id: str, item: str) -> str:
    if sys.platform != "darwin":
        raise RuntimeError("The interactive application currently requires macOS.")
    result = subprocess.run([
        "/usr/bin/security", "find-generic-password", "-s", SERVICE,
        "-a", f"{installation_id}:{item}", "-w"
    ], capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError(f"Keychain item unavailable: {item}. Unlock Keychain or restore the item.")
    return result.stdout.rstrip("\n")


def keychain_save(installation_id: str, item: str, value: str) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("The interactive application currently requires macOS.")
    if not value or any(c in value for c in "\r\n\x00"):
        raise ValueError("Invalid Keychain value")
    # Pass secret via stdin to the macOS security utility, not its process arguments.
    args = ["add-generic-password", "-U", "-s", SERVICE,
            "-a", f"{installation_id}:{item}", "-w", value]
    result = subprocess.run(["/usr/bin/security", "-i"],
                            input=shlex.join(args) + "\n", text=True,
                            capture_output=True, timeout=60)
    if result.returncode or keychain_get(installation_id, item) != value:
        raise RuntimeError("Could not save setting to macOS Keychain.")


def load_settings(home: Path) -> Settings:
    return Settings(**json.loads((home / "settings.json").read_text(encoding="utf-8")))


def ask(label: str, default: str = "") -> str:
    return input(label + (f" [{default}]" if default else "") + ": ").strip() or default


def configure_email(school: str, student: str, previous: Settings | None = None, *, prompt=ask, notify=print):
    notify("\nEmail setup\n  1. Custom SMTP / domain email\n  2. Gmail (Google App Password)")
    existing_gmail = bool(previous and previous.smtp_host.lower() == "smtp.gmail.com")
    while True:
        choice = prompt("Choose 1 or 2", "2" if existing_gmail else "1")
        if choice in ("1", "2"):
            break
        notify("Please enter 1 or 2.")
    gmail = choice == "2"
    if gmail:
        sender = email_address(prompt("Gmail address", previous.sender if existing_gmail else ""))
        if sender.rsplit("@", 1)[1].lower() != "gmail.com":
            raise ValueError("Use a gmail.com address, or choose custom SMTP for other providers.")
        host, port, user = "smtp.gmail.com", 465, sender
        notify("Use a Google App Password, not your normal Google password.")
        notify("Enable 2-Step Verification and create one at https://myaccount.google.com/apppasswords")
    else:
        prior = previous if not existing_gmail else None
        sender = email_address(prompt("Sender email", prior.sender if prior else ""))
        host = prompt("SMTP hostname (from your mail provider)", prior.smtp_host if prior else "")
        port = int(prompt("Secure SMTP port", str(prior.smtp_port if prior else 465)))
        user = prompt("SMTP username", prior.smtp_user if prior else sender)
    return Settings(
        installation_id=previous.installation_id if previous else str(uuid.uuid4()),
        school=school, student_name=student, smtp_host=host, smtp_port=port,
        smtp_user=user, sender=sender,
        sender_name=prompt("Sender display name", previous.sender_name if previous else "Grade Delivery"),
        recipient=email_address(prompt("Recipient email", previous.recipient if previous else sender)),
    ), gmail


def configure(home: Path, *, prompt=ask, secret=getpass.getpass, notify=print) -> Settings:
    if sys.platform != "darwin":
        raise RuntimeError("The interactive application currently requires macOS.")
    home = private_directory(home)
    file = home / "settings.json"
    previous = load_settings(home) if file.exists() else None
    if not previous and (home / "state.sqlite").exists():
        raise RuntimeError("Existing database has no settings. Restore settings and Keychain key; do not overwrite it.")
    notify("\nGrade Delivery · configuration\n")
    notify("Use only your own authorised student account and an authorised sender mailbox.")
    school = previous.school if previous else school_url(prompt("School ManageBac URL"))
    student = previous.student_name if previous else prompt("Exact student profile name")
    if previous:
        notify(f"School: {school}\nStudent: {student}")
        notify("To use a different school/account, use a separate data directory.")
    settings, gmail = configure_email(school, student, previous, prompt=prompt, notify=notify)
    same_login = previous is not None and (
        previous.smtp_host, previous.smtp_port, previous.smtp_user, previous.sender
    ) == (settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.sender)
    label = "Google App Password" if gmail else "SMTP password"
    password = secret(label + (" (blank to retain existing password): " if same_login else ": "))
    return save_settings(home, settings, password, previous=previous, notify=notify)


def save_settings(home: Path, settings: Settings, password: str, *, previous: Settings | None, notify=print) -> Settings:
    """Shared persistence for CLI and desktop forms. Caller holds run.lock."""
    if sys.platform != "darwin":
        raise RuntimeError("The interactive application currently requires macOS.")
    home = private_directory(home)
    file = home / "settings.json"
    current = load_settings(home) if file.exists() else None
    if current != previous:
        raise ValueError("Settings changed elsewhere. Reopen Configuration and try again.")
    if previous is None and (home / "state.sqlite").exists():
        raise RuntimeError("Existing database has no settings. Restore settings before continuing.")
    if previous and (settings.installation_id, settings.school, settings.student_name) != (
            previous.installation_id, previous.school, previous.student_name):
        raise ValueError("The saved school and student cannot be changed in this data directory.")
    if previous and (settings.sender != previous.sender or settings.recipient != previous.recipient):
        # Do not silently redirect queued private grade messages to a new address.
        from .store import Store
        key = keychain_get(previous.installation_id, "data-key")
        with Store(home / "state.sqlite", key, previous.school, previous.student_name) as store:
            if store.outstanding_count():
                raise RuntimeError("Pending or uncertain emails exist. Resolve them before changing the sender or recipient.")
    if previous:
        Fernet(keychain_get(previous.installation_id, "data-key").encode())
    same_login = previous is not None and (
        previous.smtp_host, previous.smtp_port, previous.smtp_user, previous.sender
    ) == (settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.sender)
    gmail = settings.smtp_host.lower() == "smtp.gmail.com"
    if gmail:
        password = "".join(password.split())
    if not password and not same_login:
        raise ValueError("A new mailbox password is required for this email account.")
    if not previous:
        keychain_save(settings.installation_id, "data-key", Fernet.generate_key().decode())
    if password:
        keychain_save(settings.installation_id, "smtp-password", password)
    else:
        keychain_get(settings.installation_id, "smtp-password")
    temp = home / "settings.json.tmp"
    with os.fdopen(os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as fp:
        json.dump(asdict(settings), fp, indent=2)
        fp.write("\n")
    temp.replace(file)
    notify("Configuration saved. Password and encryption key are in macOS Keychain.")
    return settings

