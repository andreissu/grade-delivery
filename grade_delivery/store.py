"""Encrypted assessment records and a transactional delivery outbox."""
from __future__ import annotations

import json
import math
import re
import sqlite3
import time
import uuid
from pathlib import Path
from datetime import date
from cryptography.fernet import Fernet
from .source import Incomplete

FIELDS = ("mark", "maximum", "ib", "criteria", "feedback")


def graded(row):
    return any(row.get(k) is not None for k in ("mark", "ib", "criteria"))


def validate(row, school):
    if not all(isinstance(row.get(k), str) and row[k] for k in ("id", "title", "subject", "url", "status")):
        raise Incomplete("Missing task fields")
    if not set(FIELDS) <= row.keys():
        raise Incomplete("Missing grade fields")
    if not re.fullmatch(r"/student/classes/\d+/core_tasks/\d+", row["id"]) or row["url"] != school + row["id"]:
        raise Incomplete("Invalid assignment identifier")
    if (row["mark"] is None) != (row["maximum"] is None):
        raise Incomplete("Incomplete points pair")
    for key in ("mark", "maximum"):
        value = row[key]
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0):
            raise Incomplete("Invalid points")
    tok_letter = bool(re.search(r"\bTOK\b|Theory of Knowledge", row["subject"], re.I) and re.fullmatch(r"[A-F][+-]?", str(row["ib"])))
    if row["ib"] is not None and row["ib"] not in tuple(str(i) for i in range(1, 8)) and not tok_letter:
        raise Incomplete("Invalid IB grade")
    if row["criteria"] is not None and (not isinstance(row["criteria"], dict) or not row["criteria"] or not all(isinstance(k, str) and isinstance(v, str) and re.fullmatch(r"\d+/\d+", v) for k,v in row["criteria"].items())):
        raise Incomplete("Invalid rubric")
    if row["feedback"] is not None and not isinstance(row["feedback"], str):
        raise Incomplete("Invalid feedback")


class Store:
    def __init__(self, path: Path, key: str, school: str, student: str):
        self.school = school
        self.box = Fernet(key.encode())
        self.db = sqlite3.connect(path, timeout=10)
        try:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS config (k TEXT PRIMARY KEY, v BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, v BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS history (t INTEGER NOT NULL, v BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS mail (id TEXT PRIMARY KEY, t INTEGER NOT NULL,
                    v BLOB NOT NULL, status TEXT NOT NULL, tries INTEGER NOT NULL, due INTEGER NOT NULL);
            """)
            identity = [school, student]
            with self.db:
                stored = self.get("identity")
                if stored is None:
                    if self.db.execute("SELECT 1 FROM tasks LIMIT 1").fetchone():
                        raise ValueError("Database is missing its account identity")
                    self.put("identity", identity)
                elif stored != identity:
                    raise ValueError("Database belongs to a different student or school")
        except Exception:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def pack(self, value):
        return self.box.encrypt(json.dumps(value, ensure_ascii=False, allow_nan=False).encode())

    def unpack(self, value):
        return json.loads(self.box.decrypt(value))

    def get(self, key, default=None):
        row = self.db.execute("SELECT v FROM config WHERE k=?", (key,)).fetchone()
        return self.unpack(row[0]) if row else default

    def put(self, key, value):
        self.db.execute("REPLACE INTO config VALUES (?,?)", (key, self.pack(value)))

    def apply(self, rows, recipient, *, recovered_dates=None):
        """Store a complete snapshot or roll back; missing tasks never imply removal."""
        if not rows or len({r.get("id") for r in rows}) != len(rows):
            raise Incomplete("Empty or duplicate snapshot")
        for row in rows:
            validate(row, self.school)
        now = int(time.time())
        changes = []
        with self.db:
            first = not self.get("baseline", False)
            pending = self.get("confirm", {})
            # Two explicit unassessed observations, not two missing observations.
            visible = {r["id"] for r in rows}
            pending = {key: value for key, value in pending.items() if key in visible}
            for row in rows:
                key = row["id"]
                old_enc = self.db.execute("SELECT v FROM tasks WHERE id=?", (key,)).fetchone()
                old = self.unpack(old_enc[0]) if old_enc else {}
                if graded(old) and not graded(row):
                    if row["status"] != "Not Assessed Yet":
                        raise Incomplete("Unconfirmed grade removal; previous snapshot retained")
                    if not pending.get(key):
                        pending[key] = True
                        continue
                pending.pop(key, None)
                if not row.get("due_date") and old.get("due_date"):
                    row = dict(row, due_date=old["due_date"])
                diff = {k for k in FIELDS if old.get(k) != row[k]}
                if diff and not first:
                    labels = []
                    if diff - {"feedback"}:
                        labels.append("Grade removed" if not graded(row) else "Grade updated" if graded(old) else "New grade")
                    if "feedback" in diff:
                        labels.append("New feedback" if not old.get("feedback") else "Feedback updated" if row["feedback"] else "Feedback removed")
                    event = [" · ".join(labels), old, row]
                    changes.append(event)
                    self.db.execute("INSERT INTO history VALUES (?,?)", (now, self.pack(event)))
                self.db.execute("REPLACE INTO tasks VALUES (?,?)", (key, self.pack(row)))
            # Enrich saved historical records by calendar ID without treating
            # them as a newly observed grade or sending historical emails.
            for key, value in (recovered_dates or {}).items():
                if key in visible:
                    continue
                try:
                    parsed = date.fromisoformat(value)
                    if parsed.isoformat() != value or not 2000 <= parsed.year <= 2100:
                        continue
                except (TypeError, ValueError):
                    continue
                saved = self.db.execute("SELECT v FROM tasks WHERE id=?", (key,)).fetchone()
                if saved:
                    record = self.unpack(saved[0])
                    if graded(record) and not record.get("due_date"):
                        self.db.execute("UPDATE tasks SET v=? WHERE id=?",
                                        (self.pack(dict(record, due_date=value)), key))
            if changes:
                self.db.execute("INSERT INTO mail VALUES (?,?,?,'pending',0,0)",
                                (uuid.uuid4().hex, now, self.pack([recipient, changes])))
            self.put("confirm", pending)
            self.put("baseline", True)
            self.put("last", now)
        return first, changes

    def outstanding_count(self):
        return self.db.execute("SELECT COUNT(*) FROM mail WHERE status!='accepted'").fetchone()[0]

    def mail_status(self):
        return dict(self.db.execute("SELECT status,COUNT(*) FROM mail GROUP BY status"))

    def review_items(self):
        return self.db.execute("SELECT id,t,status FROM mail WHERE status IN ('review','sending') ORDER BY t").fetchall()

    def resolve(self, message_id, delivered):
        with self.db:
            cur = self.db.execute("UPDATE mail SET status=?,tries=0,due=0 WHERE id=? AND status IN ('review','sending')",
                                  ("accepted" if delivered else "pending", message_id))
            if cur.rowcount != 1:
                raise ValueError("No matching review item")

    def deliver(self, sender):
        from .mailer import Uncertain
        # Any interruption while sending is ambiguous: do not retry automatically.
        with self.db:
            self.db.execute("UPDATE mail SET status='review' WHERE status='sending'")
        items = self.db.execute("SELECT id,t,v,tries FROM mail WHERE status='pending' AND due<=? ORDER BY t LIMIT 8",
                                (int(time.time()),)).fetchall()
        for mid, timestamp, payload, tries in items:
            with self.db:
                self.db.execute("UPDATE mail SET status='sending' WHERE id=?", (mid,))
            try:
                sender(mid, timestamp, self.unpack(payload))
                status = "accepted"
            except Uncertain:
                status = "review"
                print("Email delivery uncertain; review before retrying.")
            except Exception as error:
                status = "pending" if tries < 7 else "review"
                print("Email delivery failed:", type(error).__name__)
            with self.db:
                self.db.execute("UPDATE mail SET status=?,tries=?,due=? WHERE id=?",
                                (status, tries+1, int(time.time())+min(21600, 300*2**tries), mid))
        return self.mail_status()

