"""Citizen notifications (spec 10.4, 14): static templates only. Email is simulated unless SMTP is switched on (a Gmail
account with an app password works, docs/DECISIONS.md #203) or n8n sends it; WhatsApp is always simulated. Protected tickets are notified in the app only, where nobody else in the
household sees them."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Citizen, Department, Notification, Ticket
from app.i18n.templates import EMAIL_SUBJECT_DEFAULT, EMAIL_SUBJECTS, EMAIL_TRACK_LINE, NEUTRAL_DEPARTMENT, NOTIFICATIONS, localized
from app.tools import webhooks

log = logging.getLogger(__name__)


def department_for_citizen(ticket: Ticket, department: Department | None) -> str:
    if ticket.identity_protected or department is None:
        return localized(NEUTRAL_DEPARTMENT, ticket.language)
    return department.department_name


def sender() -> str:
    """Who the mail is from. A mail service such as Gmail sends only as its own account, so the placeholder address
    gives way to the account that signs in."""
    return settings.SMTP_USER if settings.SMTP_USER and (not settings.NOTIFY_FROM or settings.NOTIFY_FROM.endswith(".invalid")) else settings.NOTIFY_FROM


def email_subject(template_id: str, ticket_id: str, language: str) -> str:
    """The complaint number and what happened, in fixed words: "Nivaran AI NVR-000123: Complaint closed"."""
    return f"Nivaran AI {ticket_id}: {localized(EMAIL_SUBJECTS.get(template_id, EMAIL_SUBJECT_DEFAULT), language)}"


def email_body(message: str, ticket_id: str, language: str) -> str:
    """The fixed message, then where the citizen can see the complaint, confirm, dispute and rate it."""
    url = f"{settings.PUBLIC_API_BASE_URL.rstrip('/')}/citizen?track={ticket_id}"
    return f"{message}\n\n{localized(EMAIL_TRACK_LINE, language, url=url)}\n\nNivaran AI"


def _send_email(address: str, ticket_id: str, message: str, subject: str | None = None) -> bool:
    mail = EmailMessage()
    try:
        mail["From"], mail["To"], mail["Subject"] = sender(), address, subject or f"Nivaran AI: {ticket_id}"
        mail.set_content(message)
        if settings.SMTP_PORT == 465:  # a mail service that speaks TLS from the first byte
            with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
                if settings.SMTP_USER:
                    smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                smtp.send_message(mail)
        else:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
                smtp.starttls()
                if settings.SMTP_USER:
                    smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                smtp.send_message(mail)
        return True
    except (OSError, ValueError, smtplib.SMTPException) as exc:
        log.warning("email for %s failed: %s", ticket_id, type(exc).__name__)
        return False


def _send_through_n8n(url: str, address: str, ticket: Ticket, template_id: str, message: str) -> bool:
    """The address and the fixed message, nothing else about the citizen or the complaint. Not kept in
    `webhook_deliveries`, which officers can read, and the n8n workflow does not store its runs."""
    code = webhooks.post_json(url, {
        "event": "citizen.notification", "ticket_id": ticket.ticket_id, "template_id": template_id, "language": ticket.language,
        "to": address, "subject": f"Nivaran AI: {ticket.ticket_id}", "message": message,
    })
    if code is None or not 200 <= code < 300:
        log.warning("email through n8n for %s failed: %s", ticket.ticket_id, code or "no answer")
        return False
    return True


class Channels(list):
    """The channels used, as before, plus the ones that did not deliver."""

    failed: list[str]


def add_notifications(db: Session, ticket: Ticket, template_id: str) -> Channels:
    """Adds one row per channel to the caller's transaction and returns the channels used."""
    department = db.get(Department, ticket.department_id) if ticket.department_id else None
    message = localized(
        NOTIFICATIONS[template_id], ticket.language, ticket_id=ticket.ticket_id, sla_days=ticket.sla_days,
        department=department_for_citizen(ticket, department), status=ticket.status,
    )
    channels = {"app": True}
    citizen = db.get(Citizen, ticket.citizen_id) if ticket.citizen_id else None
    # An unclassified ticket might turn out to be sensitive, so it is treated the same way.
    if citizen and not ticket.identity_protected and ticket.category_id:
        if citizen.email:
            if settings.SMTP_ENABLED:
                channels["email"] = _send_email(citizen.email, ticket.ticket_id, email_body(message, ticket.ticket_id, ticket.language),
                                                email_subject(template_id, ticket.ticket_id, ticket.language))
            elif url := webhooks.notify_url():
                channels["email"] = _send_through_n8n(url, citizen.email, ticket, template_id, message)
            else:
                channels["email_simulated"] = True
        if citizen.phone:
            channels["whatsapp_simulated"] = True
    for channel, delivered in channels.items():
        db.add(Notification(
            ticket_id=ticket.ticket_id, channel=channel, language=ticket.language, template_id=template_id,
            message=message, delivered=delivered,
        ))
    used = Channels(channels)
    used.failed = [name for name, delivered in channels.items() if not delivered]
    return used
