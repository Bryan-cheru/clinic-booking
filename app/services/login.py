"""One-time codes. A patient proves they own a phone number before seeing its appointments."""

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import TooMany, Unauthorized, Unavailable
from app.models import LoginCode, Patient, PatientSession

CODE_LIFETIME = timedelta(minutes=5)
SESSION_LIFETIME = timedelta(hours=1)
MAX_ATTEMPTS = 5
MAX_CODES_PER_HOUR = 5


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def request_code(db: Session, phone: str, now: datetime) -> str:
    if not settings.demo_mode:
        # Connect an SMS provider here.
        raise Unavailable("sms_not_configured", "Login codes cannot be sent yet. Please contact the clinic.")
    recent = db.scalar(
        select(func.count()).where(LoginCode.phone == phone, LoginCode.created_at > now - timedelta(hours=1))
    )
    if recent >= MAX_CODES_PER_HOUR:
        raise TooMany("too_many_codes", "Too many codes requested. Try again in an hour.")
    code = f"{secrets.randbelow(10**6):06d}"
    db.add(LoginCode(phone=phone, code_hash=digest(code), attempts=0, created_at=now))
    db.commit()
    return code


def verify_code(db: Session, phone: str, code: str, now: datetime) -> tuple[str, PatientSession]:
    wrong = Unauthorized("wrong_code", "That code is wrong or has expired.")
    login = db.scalar(
        select(LoginCode)
        .where(LoginCode.phone == phone)
        .order_by(LoginCode.created_at.desc(), LoginCode.id.desc())
        .limit(1)
        .with_for_update()
    )
    if (
        login is None
        or login.used_at
        or login.attempts >= MAX_ATTEMPTS
        or now > login.created_at + CODE_LIFETIME
    ):
        raise wrong
    login.attempts += 1
    patient = db.scalar(select(Patient).where(Patient.phone == phone))
    if not hmac.compare_digest(login.code_hash, digest(code)) or patient is None:
        db.commit()
        raise wrong

    login.used_at = now
    patient.phone_verified_at = patient.phone_verified_at or now
    token = secrets.token_urlsafe(32)
    session = PatientSession(
        token_hash=digest(token), patient_id=patient.id, expires_at=now + SESSION_LIFETIME
    )
    db.add(session)
    db.commit()
    return token, session


def patient_for_token(db: Session, token: str, now: datetime) -> uuid.UUID | None:
    session = db.get(PatientSession, digest(token))
    return session.patient_id if session and session.expires_at > now else None
