"""Local, opt-in desktop scheduling. No daemon or cloud service is installed."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
import time
import subprocess
import sys

from .config import private_directory

INTERVALS = (15, 30, 60, 120, 240)
FILENAME = "schedule.json"


@dataclass(frozen=True)
class SchedulePreferences:
    enabled: bool = False
    minutes: int = 60
    keep_awake: bool = False

    def __post_init__(self):
        if type(self.enabled) is not bool or type(self.keep_awake) is not bool or type(self.minutes) is not int or self.minutes not in INTERVALS:
            raise ValueError("Invalid schedule preferences.")


def load_preferences(home: Path) -> SchedulePreferences:
    try:
        data = json.loads((home / FILENAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return SchedulePreferences()
    if not isinstance(data, dict) or set(data) not in ({"enabled", "minutes"}, {"enabled", "minutes", "keep_awake"}):
        raise ValueError("Invalid schedule preferences.")
    return SchedulePreferences(**data)


def save_preferences(home: Path, preferences: SchedulePreferences):
    """Atomically replace only the non-secret schedule setting in the private directory."""
    home = private_directory(home)
    fd, name = tempfile.mkstemp(prefix=".schedule-", dir=home)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"enabled": preferences.enabled, "minutes": preferences.minutes, "keep_awake": preferences.keep_awake}, handle)
            handle.write("\n")
        os.replace(name, home / FILENAME)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class PowerAssertion:
    """Optional AC-only system-sleep assertion; display sleep is untouched.

    caffeinate exits with the parent PID or when disabled. It cannot wake a
    sleeping Mac, override lid closure or guarantee a locked browser session.
    """
    def __init__(self):
        self.process = None
        self.error = False

    def set_enabled(self, enabled):
        self.error = False
        if self.process and self.process.poll() is None:
            if enabled:return
            self.process.terminate()
        self.process = None
        if enabled and sys.platform == "darwin":
            try:
                self.process = subprocess.Popen(["/usr/bin/caffeinate", "-s", "-w", str(os.getpid())],
                                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.error = True


class CheckSchedule:
    """A single deadline measured from startup or the last completed check.

    Missed intervals are never replayed; a failed check pauses this session.
    All transitions are called on the UI thread, not from the worker.
    """

    def __init__(self, preferences=SchedulePreferences(), *, clock=time.monotonic):
        self.clock = clock
        self.configure(preferences)

    def configure(self, preferences):
        self.preferences = preferences
        self.paused = False
        self.deadline = self.clock() + preferences.minutes * 60 if preferences.enabled else None

    def due(self):
        return self.deadline is not None and self.clock() >= self.deadline

    def started(self):
        self.deadline = None

    def finished(self, success):
        if not self.preferences.enabled:
            return
        self.paused = not success
        self.deadline = self.clock() + self.preferences.minutes * 60 if success else None

    def summary(self):
        if not self.preferences.enabled:
            return "Scheduled checks: off"
        if self.paused:
            return "Scheduled checks paused • complete a manual check or save schedule again"
        if self.deadline is None:
            return "Scheduled checks: running"
        minutes = max(0, int((self.deadline - self.clock() + 59) // 60))
        return f"Scheduled checks: every {self.preferences.minutes} min • " + (
            f"next in {minutes} min" if minutes else "due when ready")
