"""Citizen authentication and email verification endpoints (/api/auth/*)."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.schemas import Language
from app.config import settings
from app.db.models import AuthSession, Citizen, CitizenAccount
from app.db.session import get_db
from app.services import auth as auth_service
from app.services import privacy
from app.services.audit import write_audit
from app.services.ratelimit import check as check_rate

router = APIRouter(prefix="/api/auth", tags=["auth"])


Profession = Literal["student", "farmer", "teacher"]
Gender = Literal["male", "female", "other", "prefer_not_to_say"]


class RegisterIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    full_name: str = Field(min_length=2, max_length=120)
    profession: Profession
    gender: Gender
    email: str = Field(min_length=3, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    password: str = Field(min_length=8, max_length=128)
    preferred_language: Language = "en"
    consent: bool = False


class VerifyIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=200)
    code: str = Field(min_length=6, max_length=6)


class ResendIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=200)


class LoginIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=128)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _bearer_token(authorization: str) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(401, "authentication token required")
    return token.strip()


def _session_account(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> tuple[AuthSession, CitizenAccount, Citizen]:
    raw_token = _bearer_token(authorization)
    session_row = db.get(AuthSession, auth_service.hash_token(raw_token))
    now = dt.datetime.now(dt.UTC)
    if session_row is None or session_row.revoked_at is not None or session_row.expires_at <= now:
        raise HTTPException(401, "invalid or expired session")
    account = db.get(CitizenAccount, session_row.account_id)
    if account is None or not account.is_verified:
        raise HTTPException(401, "account is not verified")
    citizen = db.get(Citizen, account.citizen_id)
    if citizen is None:
        raise HTTPException(401, "citizen record not found")
    return session_row, account, citizen


def _delivery_payload(delivery: str, code: str) -> dict:
    payload: dict = {
        "delivery": delivery,
        "expires_in_seconds": auth_service.OTP_EXPIRE_MINUTES * 60,
    }
    if delivery != "real" and settings.DEMO_MODE:
        payload["demo_code"] = code
    return payload


@router.get("/config")
def auth_config() -> dict:
    """What the account pages need to know before they draw: is there an email code step?"""
    return {"email_verification": settings.EMAIL_VERIFICATION_REQUIRED}


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)) -> dict:
    check_rate(f"auth:register:{_client_ip(request)}", 20, 3600)
    email = auth_service.normalize_email(body.email)
    if not auth_service.is_valid_email(email):
        raise HTTPException(422, "please enter a valid email address")
    if not body.consent:
        raise HTTPException(422, "please accept the privacy notice to register")

    existing = db.scalar(select(CitizenAccount).where(CitizenAccount.email == email))
    if existing is not None:
        raise HTTPException(409, "An account with this email already exists. Please sign in or verify your email.")

    citizen = Citizen(
        citizen_id=uuid.uuid4(),
        display_name=body.full_name,
        phone=body.phone or None,
        email=email,
        preferred_language=body.preferred_language,
    )
    privacy.give_consent(citizen)
    db.add(citizen)
    db.flush()

    account = CitizenAccount(
        account_id=uuid.uuid4(),
        citizen_id=citizen.citizen_id,
        email=email,
        full_name=body.full_name,
        profession=body.profession,
        gender=body.gender,
        phone=body.phone or None,
        password_hash=auth_service.hash_password(body.password),
        is_verified=False,
    )
    db.add(account)
    db.flush()

    if not settings.EMAIL_VERIFICATION_REQUIRED:
        # No code step for now (docs/DECISIONS.md #177): the account is usable at once and the citizen is signed in.
        account.is_verified = True
        account.verified_at = dt.datetime.now(dt.UTC)
        token, expires_at = auth_service.create_session(db, account.account_id)
        write_audit(
            db,
            actor_type="CITIZEN",
            actor_id=str(citizen.citizen_id),
            step="auth:register",
            action="account_registered",
            affected_record=f"citizen_accounts/{account.account_id}",
            output={"delivery": "none", "email_verification": False},
            reason="A new citizen account was registered. Email verification is switched off, so it was signed in at once.",
        )
        db.commit()
        return {
            "account_id": str(account.account_id),
            "email": email,
            "verified": True,
            "delivery": "none",
            "token": token,
            "expires_at": expires_at.isoformat(),
            "citizen_id": str(citizen.citizen_id),
            "user": auth_service.serialize_user(account, body.preferred_language),
        }

    code, _ = auth_service.issue_verification_code(db, account.account_id)
    delivery = auth_service.send_verification_email(email, body.full_name, code)
    if delivery == "failed":
        db.rollback()
        raise HTTPException(503, "could not send verification email, please try again later")

    write_audit(
        db,
        actor_type="CITIZEN",
        actor_id=str(citizen.citizen_id),
        step="auth:register",
        action="account_registered",
        affected_record=f"citizen_accounts/{account.account_id}",
        output={"delivery": delivery},
        reason="A new citizen account was registered and awaits email verification.",
    )
    db.commit()

    return {
        "account_id": str(account.account_id),
        "email": email,
        "verified": False,
        **_delivery_payload(delivery, code),
    }


@router.post("/verify")
def verify_email(body: VerifyIn, request: Request, db: Session = Depends(get_db)) -> dict:
    email = auth_service.normalize_email(body.email)
    check_rate(f"auth:verify:{_client_ip(request)}", 30, 600)
    check_rate(f"auth:verify:{email}", 10, 600)

    if not auth_service.is_valid_email(email):
        raise HTTPException(422, "please enter a valid email address")
    if not auth_service.CODE_RE.match(body.code):
        raise HTTPException(422, "verification code must be 6 digits")

    account = db.scalar(select(CitizenAccount).where(CitizenAccount.email == email).with_for_update())
    if account is None:
        raise HTTPException(400, "invalid or expired verification code")
    if account.is_verified:
        raise HTTPException(409, "this email is already verified; please sign in")

    row = auth_service.latest_active_code(db, account.account_id)
    now = dt.datetime.now(dt.UTC)
    if row is None or row.expires_at <= now:
        raise HTTPException(400, "verification code has expired; please request a new one")
    if row.attempts >= auth_service.OTP_MAX_ATTEMPTS:
        row.used_at = now
        db.commit()
        raise HTTPException(429, "too many incorrect attempts; please request a new code")

    if not auth_service.verify_otp(body.code, row.code_hash):
        row.attempts += 1
        remaining = auth_service.OTP_MAX_ATTEMPTS - row.attempts
        if remaining <= 0:
            row.used_at = now
        db.commit()
        if remaining <= 0:
            raise HTTPException(429, "too many incorrect attempts; please request a new code")
        raise HTTPException(400, f"incorrect verification code ({remaining} attempts left)")

    row.used_at = now
    account.is_verified = True
    account.verified_at = now
    token, expires_at = auth_service.create_session(db, account.account_id)
    citizen = db.get(Citizen, account.citizen_id)
    preferred_language = citizen.preferred_language if citizen else "en"

    write_audit(
        db,
        actor_type="CITIZEN",
        actor_id=str(account.citizen_id),
        step="auth:verify",
        action="email_verified",
        affected_record=f"citizen_accounts/{account.account_id}",
        reason="The citizen verified their email address and signed in.",
    )
    db.commit()

    return {
        "token": token,
        "expires_at": expires_at.isoformat(),
        "citizen_id": str(account.citizen_id),
        "user": auth_service.serialize_user(account, preferred_language),
    }


@router.post("/resend-code")
def resend_code(body: ResendIn, request: Request, db: Session = Depends(get_db)) -> dict:
    email = auth_service.normalize_email(body.email)
    check_rate(f"auth:resend:{_client_ip(request)}", 15, 600)
    check_rate(f"auth:resend:{email}", 5, 600)

    if not auth_service.is_valid_email(email):
        raise HTTPException(422, "please enter a valid email address")

    account = db.scalar(select(CitizenAccount).where(CitizenAccount.email == email).with_for_update())
    if account is None:
        # Generic response avoids revealing whether an email is registered.
        return {
            "sent": True,
            "delivery": "real" if settings.SMTP_ENABLED and settings.SMTP_HOST else "simulated",
            "expires_in_seconds": auth_service.OTP_EXPIRE_MINUTES * 60,
        }
    if account.is_verified:
        raise HTTPException(409, "this email is already verified; please sign in")

    code, _ = auth_service.issue_verification_code(db, account.account_id)
    delivery = auth_service.send_verification_email(email, account.full_name, code)
    if delivery == "failed":
        db.rollback()
        raise HTTPException(503, "could not send verification email, please try again later")

    write_audit(
        db,
        actor_type="CITIZEN",
        actor_id=str(account.citizen_id),
        step="auth:resend",
        action="code_resent",
        affected_record=f"citizen_accounts/{account.account_id}",
        output={"delivery": delivery},
        reason="A new email verification code was issued.",
    )
    db.commit()

    return {"sent": True, **_delivery_payload(delivery, code)}


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)) -> dict:
    email = auth_service.normalize_email(body.email)
    check_rate(f"auth:login:{_client_ip(request)}", 30, 600)
    check_rate(f"auth:login:{email}", 10, 600)

    if not auth_service.is_valid_email(email):
        raise HTTPException(422, "please enter a valid email address")

    account = db.scalar(select(CitizenAccount).where(CitizenAccount.email == email))
    if account is None:
        auth_service.verify_dummy_password(body.password)
        raise HTTPException(401, "invalid email or password")

    if not auth_service.verify_password(body.password, account.password_hash):
        raise HTTPException(401, "invalid email or password")

    if not account.is_verified:
        if settings.EMAIL_VERIFICATION_REQUIRED:
            raise HTTPException(403, "Please verify your email address before signing in.")
        # Registered while the code step was on and never finished it; with the step off the account is usable.
        account.is_verified = True
        account.verified_at = dt.datetime.now(dt.UTC)

    token, expires_at = auth_service.create_session(db, account.account_id)
    citizen = db.get(Citizen, account.citizen_id)
    preferred_language = citizen.preferred_language if citizen else "en"

    write_audit(
        db,
        actor_type="CITIZEN",
        actor_id=str(account.citizen_id),
        step="auth:login",
        action="signed_in",
        affected_record=f"citizen_accounts/{account.account_id}",
        reason="The citizen signed in with verified credentials.",
    )
    db.commit()

    return {
        "token": token,
        "expires_at": expires_at.isoformat(),
        "citizen_id": str(account.citizen_id),
        "user": auth_service.serialize_user(account, preferred_language),
    }


@router.get("/me")
def me(ctx: tuple[AuthSession, CitizenAccount, Citizen] = Depends(_session_account)) -> dict:
    session_row, account, citizen = ctx
    return {
        "citizen_id": str(citizen.citizen_id),
        "expires_at": session_row.expires_at.isoformat(),
        "user": auth_service.serialize_user(account, citizen.preferred_language),
    }


@router.post("/logout")
def logout(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> dict:
    if authorization:
        scheme, _, raw_token = authorization.partition(" ")
        if scheme.lower() == "bearer" and raw_token.strip():
            session_row = db.get(AuthSession, auth_service.hash_token(raw_token.strip()))
            if session_row is not None and session_row.revoked_at is None:
                session_row.revoked_at = dt.datetime.now(dt.UTC)
                account = db.get(CitizenAccount, session_row.account_id)
                if account is not None:
                    write_audit(
                        db,
                        actor_type="CITIZEN",
                        actor_id=str(account.citizen_id),
                        step="auth:logout",
                        action="signed_out",
                        affected_record=f"citizen_accounts/{account.account_id}",
                        reason="The citizen signed out and revoked the session.",
                    )
                db.commit()
    return {"ok": True}
