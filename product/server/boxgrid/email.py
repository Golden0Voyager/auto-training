from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path

from .config import Settings


class LogEmailSender:
    def __init__(self, path: Path):
        self.path = Path(path)

    def send(self, to: str, subject: str, body: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(f"to={to}\nsubject={subject}\n{body}\n---\n")


class SmtpEmailSender:
    def __init__(self, settings: Settings):
        if not settings.smtp_host or not settings.smtp_from:
            raise ValueError("SMTP_HOST and SMTP_FROM are required for smtp backend")
        self.settings = settings

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self.settings.smtp_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port or 587) as smtp:
            smtp.starttls()
            if self.settings.smtp_user:
                smtp.login(self.settings.smtp_user, self.settings.smtp_password or "")
            smtp.send_message(message)


def build_sender(settings: Settings):
    if settings.email_backend == "smtp":
        return SmtpEmailSender(settings)
    return LogEmailSender(settings.db_path.parent / "outbox.log")
