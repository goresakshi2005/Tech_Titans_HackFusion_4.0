"""Sends one test email with the app's own sending code, to check the SMTP_* values in .env (for example a Gmail
account with an app password). Needs no database. Prints whether it was sent, never the settings themselves.

    cd apps/api
    .venv/Scripts/python ../../scripts/send_test_email.py someone@example.com
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.config import settings  # noqa: E402
from app.i18n.templates import NOTIFICATIONS, localized  # noqa: E402
from app.services import notifications  # noqa: E402

if len(sys.argv) != 2 or "@" not in sys.argv[1]:
    sys.exit("Give one email address to send the test to.")
missing = [name for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD") if not getattr(settings, name)]
if not settings.SMTP_ENABLED or missing:
    sys.exit("Not sent. In .env set SMTP_ENABLED=true" + (f" and fill: {', '.join(missing)}" if missing else "") + ".")

ticket_id, template = "NVR-TEST", "RESOLUTION_PROPOSED"
message = localized(NOTIFICATIONS[template], "en", ticket_id=ticket_id, sla_days=3, department="Test Department", status="RESOLVED_PENDING_CONFIRMATION")
sent = notifications._send_email(sys.argv[1], ticket_id, notifications.email_body(message, ticket_id, "en"), notifications.email_subject(template, ticket_id, "en"))
print("Sent. Check the inbox, and the spam folder." if sent else "Not sent: the mail service refused. Check the address and the app password.")
sys.exit(0 if sent else 1)
