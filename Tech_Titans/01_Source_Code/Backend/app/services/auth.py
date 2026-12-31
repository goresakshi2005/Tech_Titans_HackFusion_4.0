"""Citizen authentication and email verification helpers.

Uses Python standard library primitives only (scrypt + HMAC constant-time comparison + SHA-256
token/code hashing) so no extra runtime dependencies are needed.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import logging
import re
import secrets
import smtplib
import uuid
from email.message import EmailMessage

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import AuthSession, CitizenAccount, VerificationCode

log = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CODE_RE = re.compile(r"^\d{6}$")

OTP_PURPOSE_EMAIL_VERIFY = "email_verify"
OTP_EXPIRE_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
SESSION_EXPIRE_DAYS = 7

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def normalize_email(email: str) -> str:
    return email.strip().lower()


def is_valid_email(email: str) -> bool:
    return bool(email) and len(email) <= 200 and bool(EMAIL_RE.match(email))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_hex, hash_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password("dummy-password-for-timing")


def verify_dummy_password(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(code: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.sha256(salt + code.encode("utf-8")).digest()
    return f"{salt.hex()}${digest.hex()}"


def verify_otp(code: str, stored: str) -> bool:
    try:
        salt_hex, hash_hex = stored.split("$")
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.sha256(salt + code.encode("utf-8")).digest()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_verification_code(
    db: Session,
    account_id: uuid.UUID,
    purpose: str = OTP_PURPOSE_EMAIL_VERIFY,
) -> tuple[str, dt.datetime]:
    """Invalidate any previous active code for the account and create a fresh 6-digit OTP."""
    now = dt.datetime.now(dt.UTC)
    db.execute(
        update(VerificationCode)
        .where(
            VerificationCode.account_id == account_id,
            VerificationCode.purpose == purpose,
            VerificationCode.used_at.is_(None),
        )
        .values(used_at=now)
    )
    code = generate_otp()
    expires_at = now + dt.timedelta(minutes=OTP_EXPIRE_MINUTES)
    db.add(
        VerificationCode(
            account_id=account_id,
            code_hash=hash_otp(code),
            purpose=purpose,
            expires_at=expires_at,
        )
    )
    db.flush()
    return code, expires_at


def latest_active_code(
    db: Session,
    account_id: uuid.UUID,
    purpose: str = OTP_PURPOSE_EMAIL_VERIFY,
) -> VerificationCode | None:
    return db.scalar(
        select(VerificationCode)
        .where(
            VerificationCode.account_id == account_id,
            VerificationCode.purpose == purpose,
            VerificationCode.used_at.is_(None),
        )
        .order_by(VerificationCode.id.desc())
        .limit(1)
        .with_for_update()
    )


def create_session(db: Session, account_id: uuid.UUID) -> tuple[str, dt.datetime]:
    token = secrets.token_urlsafe(32)
    expires_at = dt.datetime.now(dt.UTC) + dt.timedelta(days=SESSION_EXPIRE_DAYS)
    db.add(
        AuthSession(
            token_hash=hash_token(token),
            account_id=account_id,
            expires_at=expires_at,
        )
    )
    db.flush()
    return token, expires_at


def send_verification_email(email: str, full_name: str, code: str) -> str:
    """Deliver verification code via SMTP if configured; otherwise simulate."""
    if not settings.SMTP_ENABLED or not settings.SMTP_HOST:
        return "simulated"
    sender = settings.NOTIFY_FROM or settings.SMTP_USER
    if not sender or sender.endswith(".invalid"):
        sender = settings.SMTP_USER or sender
    message = EmailMessage()
    message["From"] = sender
    message["To"] = email
    message["Subject"] = "Nivaran AI: Your email verification code"
    message.set_content(
        f"Hello {full_name},\n\n"
        f"Your Nivaran AI verification code is: {code}\n\n"
        f"This code expires in {OTP_EXPIRE_MINUTES} minutes. "
        "If you did not request this, you can safely ignore this email.\n"
    )
    try:
        if settings.SMTP_PORT == 465:
            with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
                if settings.SMTP_USER:
                    smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls()
                smtp.ehlo()
                if settings.SMTP_USER:
                    smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                smtp.send_message(message)
        return "real"
    except (OSError, ValueError, smtplib.SMTPException) as exc:
        log.warning("verification email delivery failed: %s: %s", type(exc).__name__, exc)
        return "failed"


def serialize_user(account: CitizenAccount, preferred_language: str = "en") -> dict:
    return {
        "account_id": str(account.account_id),
        "full_name": account.full_name,
        "profession": account.profession,
        "gender": account.gender,
        "email": account.email,
        "phone": account.phone,
        "is_verified": account.is_verified,
        "verified_at": account.verified_at.isoformat() if account.verified_at else None,
        "preferred_language": preferred_language,
    }
