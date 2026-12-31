"""Tests for citizen authentication and email verification (/api/auth/*)."""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.db.models import CitizenAccount, VerificationCode
from app.services import auth as auth_service


@pytest.fixture
def code_step(monkeypatch):
    """The email code step switched on, as it is once a mail server is set up (docs/DECISIONS.md #177)."""
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)


def test_password_and_otp_hashing():
    pw_hash = auth_service.hash_password("StrongPass123")
    assert pw_hash.startswith("scrypt$")
    assert auth_service.verify_password("StrongPass123", pw_hash)
    assert not auth_service.verify_password("WrongPass123", pw_hash)
    assert not auth_service.verify_password("StrongPass123", "not-a-valid-hash")

    otp = auth_service.generate_otp()
    assert len(otp) == 6 and otp.isdigit()
    otp_hash = auth_service.hash_otp(otp)
    assert auth_service.verify_otp(otp, otp_hash)
    assert not auth_service.verify_otp("000000" if otp != "000000" else "111111", otp_hash)


def test_email_validation():
    assert auth_service.normalize_email("  User@Example.COM ") == "user@example.com"
    assert auth_service.is_valid_email("user@example.com")
    assert not auth_service.is_valid_email("not-an-email")
    assert not auth_service.is_valid_email("missing@domain")


def test_register_verify_login_me_logout_flow(client, db, code_step):
    email = "verify-flow@example.com"
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Asha Patil",
            "profession": "teacher",
            "gender": "female",
            "email": email,
            "password": "SafePassword1",
            "preferred_language": "mr",
            "consent": True,
        },
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["verified"] is False
    assert body["email"] == email
    assert body["delivery"] == "simulated"
    code = body["demo_code"]
    assert len(code) == 6

    # Duplicate email is rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Asha Patil",
            "profession": "student",
            "gender": "female",
            "email": email,
            "password": "SafePassword1",
            "consent": True,
        },
    )
    assert dup.status_code == 409

    # Login before verification is blocked with 403
    unverified_login = client.post("/api/auth/login", json={"email": email, "password": "SafePassword1"})
    assert unverified_login.status_code == 403

    # Wrong code is rejected
    bad_code = "000000" if code != "000000" else "111111"
    bad_verify = client.post("/api/auth/verify", json={"email": email, "code": bad_code})
    assert bad_verify.status_code == 400

    # Correct code verifies the account and starts a session
    verified = client.post("/api/auth/verify", json={"email": email, "code": code})
    assert verified.status_code == 200
    session = verified.json()
    assert session["user"]["is_verified"] is True
    assert session["user"]["profession"] == "teacher"
    assert session["user"]["gender"] == "female"
    assert session["user"]["preferred_language"] == "mr"
    token = session["token"]

    # /me works with valid bearer token
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["citizen_id"] == session["citizen_id"]

    # Wrong password returns 401
    bad_login = client.post("/api/auth/login", json={"email": email, "password": "WrongPassword"})
    assert bad_login.status_code == 401

    # Valid login returns a new session token
    login = client.post("/api/auth/login", json={"email": email, "password": "SafePassword1"})
    assert login.status_code == 200
    login_token = login.json()["token"]

    # Logout revokes the token
    out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {login_token}"})
    assert out.status_code == 200
    after_logout = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login_token}"})
    assert after_logout.status_code == 401


def test_expired_and_resent_codes(client, db, code_step):
    email = "resend-flow@example.com"
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Rohan Kale",
            "profession": "farmer",
            "gender": "male",
            "email": email,
            "password": "SafePassword2",
            "consent": True,
        },
    )
    assert reg.status_code == 201
    old_code = reg.json()["demo_code"]

    account = db.scalar(select(CitizenAccount).where(CitizenAccount.email == email))
    assert account is not None

    # Expire the initial code
    db.execute(
        update(VerificationCode)
        .where(VerificationCode.account_id == account.account_id)
        .values(expires_at=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1))
    )
    db.commit()

    expired_resp = client.post("/api/auth/verify", json={"email": email, "code": old_code})
    assert expired_resp.status_code == 400

    # Resend generates a fresh code and invalidates the old one
    resent = client.post("/api/auth/resend-code", json={"email": email})
    assert resent.status_code == 200
    new_code = resent.json()["demo_code"]

    ok = client.post("/api/auth/verify", json={"email": email, "code": new_code})
    assert ok.status_code == 200


def test_without_the_code_step_a_new_account_is_signed_in_at_once(client, db, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", False)
    assert client.get("/api/auth/config").json() == {"email_verification": False}
    email = "no-code-step@example.com"
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Ravi Kale", "profession": "farmer", "gender": "male", "email": email,
              "password": "SafePassword1", "preferred_language": "hi", "consent": True},
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["verified"] is True and body["delivery"] == "none"
    assert "demo_code" not in body  # no code is made, so none can leak to the page
    assert body["user"]["is_verified"] is True and body["user"]["preferred_language"] == "hi"

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.json()["citizen_id"] == body["citizen_id"]
    assert db.scalar(select(VerificationCode).join(CitizenAccount).where(CitizenAccount.email == email)) is None

    login = client.post("/api/auth/login", json={"email": email, "password": "SafePassword1"})
    assert login.status_code == 200


def test_an_account_left_unverified_can_sign_in_once_the_code_step_is_off(client, db, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    assert client.get("/api/auth/config").json() == {"email_verification": True}
    email = "left-unverified@example.com"
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Meera Jadhav", "profession": "student", "gender": "female", "email": email,
              "password": "SafePassword1", "consent": True},
    )
    assert reg.status_code == 201 and reg.json()["verified"] is False
    assert client.post("/api/auth/login", json={"email": email, "password": "SafePassword1"}).status_code == 403

    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", False)
    login = client.post("/api/auth/login", json={"email": email, "password": "SafePassword1"})
    assert login.status_code == 200 and login.json()["user"]["is_verified"] is True

