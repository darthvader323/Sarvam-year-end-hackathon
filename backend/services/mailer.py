"""Invitation emails over plain SMTP. Without SMTP settings nothing is sent, and the app says so."""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from core.config import Settings
from core.logging import get_logger

logger = get_logger(__name__)


def _one_line(value: str) -> str:
    return " ".join(value.split())


def invitation_text(*, inviter: str, person: str, role: str, email: str, link: str) -> tuple[str, str]:
    person = _one_line(person)
    subject = f"You're invited to {person}'s family archive"
    body = (
        f"{_one_line(inviter)} has invited you to {person}'s archive on The Last Human, as {role}.\n\n"
        f"Open this link to accept or decline:\n{link}\n\n"
        f"Sign in, or create an account, with this address: {email}\n\n"
        "If you don't know who sent this, ignore it. Nothing is shared until you accept."
    )
    return subject, body


def send_mail(settings: Settings, to: str, subject: str, body: str) -> bool:
    """True if the mail server accepted it. Never raises: an invitation stands without its email."""
    if not (settings.smtp_host and settings.smtp_from):
        return False
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.smtp_from, to, subject
    message.set_content(body)
    try:
        tls = ssl.create_default_context()
        if settings.smtp_port == 465:
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20, context=tls)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
        with server:
            if settings.smtp_port != 465:
                server.starttls(context=tls)
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(message)
        return True
    except (OSError, smtplib.SMTPException) as exc:
        logger.warning("Invitation email not sent", extra={"structured": {"exception_type": type(exc).__name__}})
        return False
