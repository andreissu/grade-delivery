"""TLS-authenticated SMTP and escaped, multipart HTML notifications."""
from __future__ import annotations

from datetime import datetime
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate
from html import escape
import smtplib
import ssl
from .config import Settings, email_address


class Uncertain(Exception):
    """SMTP may have accepted the message; do not retry without review."""


def result(row):
    parts = []
    if row.get("mark") is not None:
        a, b = row["mark"], row["maximum"]
        parts.append(f"{a:g} / {b:g}" + (f" ({100*a/b:.1f}%)" if b else ""))
    if row.get("ib") is not None:
        parts.append("IB " + str(row["ib"]))
    if row.get("criteria"):
        parts.extend(f"{k} {v}" for k,v in row["criteria"].items())
    return " · ".join(parts) or "No published mark"


def test_event():
    return [["Fictional test · New grade", {}, {
        "subject": "Astronomy HL", "title": "Orbital motion (example)",
        "mark": 17, "maximum": 20, "feedback": "Example only. No student data."
    }]]


def build_message(settings: Settings, mid, timestamp, payload):
    recipient, events = payload
    recipient = email_address(recipient)
    msg = EmailMessage()
    msg["To"] = Address(addr_spec=recipient)
    msg["From"] = Address(display_name=settings.sender_name, addr_spec=settings.sender)
    msg["Subject"] = "Grade Delivery | " + (events[0][0] if len(events)==1 else f"{len(events)} assessment updates")
    msg["Message-ID"] = f"<{mid}@{settings.sender.rsplit('@',1)[1]}>"
    msg["Date"] = formatdate(timestamp, localtime=True)
    stamp = datetime.fromtimestamp(timestamp).astimezone().strftime("%d %b %Y · %H:%M %Z")
    plain = ["GRADE DELIVERY", stamp]
    html = ('<div style="background:#f3f5f4;color:#172e29;padding:24px;font:16px/1.5 Arial,sans-serif">'
            '<div style="max-width:620px;margin:auto"><div style="font-size:13px;font-weight:bold;letter-spacing:1px">GRADE DELIVERY</div>'
            f'<p style="color:#53665f">{escape(stamp)}</p>')
    for label, old, row in events:
        lines = [label, row.get("subject"), row["title"], result(row)]
        if old:
            lines.append("Previously: " + result(old))
        if row.get("feedback"):
            lines.append("Teacher feedback: " + row["feedback"])
        plain.extend([s for s in lines if s])
        html += '<div style="background:#fff;border:1px solid #dfe6e2;border-radius:12px;padding:20px;margin:16px 0;overflow-wrap:anywhere">'
        for index, value in enumerate(lines):
            if value:
                html += f'<div style="margin-bottom:8px;font-size:{21 if index in (2,3) else 15}px;font-weight:{700 if index in (0,2,3) else 400}">{escape(value).replace(chr(10), "<br>")}</div>'
        url = row.get("url", "")
        if url.startswith(settings.school + "/student/classes/"):
            html += f'<a style="color:#205947" href="{escape(url, quote=True)}">Open assignment in ManageBac</a>'
            plain.append(url)
        html += '</div>'
        plain.append("")
    html += '<p style="font-size:12px;color:#53665f">Sent by your local Grade Delivery installation.</p></div></div>'
    msg.set_content("\n".join(plain))
    msg.add_alternative(html, subtype="html")
    return msg


def send(settings, password, mid, timestamp, payload):
    msg = build_message(settings, mid, timestamp, payload)
    recipient = email_address(payload[0])
    tls = ssl.create_default_context()
    if settings.smtp_port == 465:
        smtp = smtplib.SMTP_SSL(settings.smtp_host, 465, timeout=20, context=tls)
    else:
        smtp = smtplib.SMTP(settings.smtp_host, 587, timeout=20)
    try:
        if settings.smtp_port == 587:
            smtp.ehlo()
            smtp.starttls(context=tls)
            smtp.ehlo()
        smtp.login(settings.smtp_user, password)
        try:
            refused = smtp.send_message(msg, from_addr=settings.sender, to_addrs=[recipient])
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
        except smtplib.SMTPResponseException:
            raise
        except smtplib.SMTPRecipientsRefused:
            raise
        except (smtplib.SMTPServerDisconnected, OSError) as exc:
            raise Uncertain from exc
    finally:
        # A socket-close error must not turn a successful SMTP handoff into a retry.
        try:
            smtp.close()
        except OSError:
            pass
