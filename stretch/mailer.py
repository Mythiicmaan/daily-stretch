"""Email reminders (the backup to phone notifications), sent over SMTP with STARTTLS.

Use an app-specific password (for Gmail: Google Account > Security > App passwords), stored
only in config.toml. The sending account is ``[email] username``; each profile sets its own
address to receive reminders.
"""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage


class MailNotConfigured(RuntimeError):
    pass


def mail_ready(email_cfg: dict) -> bool:
    return bool(email_cfg.get("username") and email_cfg.get("app_password"))


def send_email(email_cfg: dict, to: str, subject: str, body: str, smtp=smtplib.SMTP) -> None:
    if not mail_ready(email_cfg):
        raise MailNotConfigured("Email isn't set up on the server yet (no app password).")
    if not to or "@" not in to:
        raise MailNotConfigured("No email address is set for this profile.")
    msg = EmailMessage()
    msg["From"] = email_cfg["username"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    host = email_cfg.get("smtp_host") or "smtp.gmail.com"
    port = int(email_cfg.get("smtp_port") or 587)
    with smtp(host, port, timeout=20) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(email_cfg["username"], email_cfg["app_password"])
        s.send_message(msg)
