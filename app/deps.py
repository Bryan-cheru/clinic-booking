import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.errors import Unauthorized
from app.models import Patient
from app.services.login import phone_for_token

admin_header = APIKeyHeader(name="X-Admin-Key", auto_error=False, description="Clinic staff")
bearer = HTTPBearer(auto_error=False, description="Patient token from /login/verify")


def get_now() -> datetime:
    return datetime.now(UTC)


Db = Annotated[Session, Depends(get_db)]
Now = Annotated[datetime, Depends(get_now)]


def is_clinic(key: Annotated[str | None, Depends(admin_header)]) -> bool:
    """No key means a patient. A wrong key is an error, so staff do not act as a patient by mistake."""
    if key is None:
        return False
    if not settings.admin_key or not secrets.compare_digest(key.encode(), settings.admin_key.encode()):
        raise Unauthorized("wrong_admin_key", "The admin key is not valid.")
    return True


ByClinic = Annotated[bool, Depends(is_clinic)]


def require_clinic(by_clinic: ByClinic) -> None:
    if not by_clinic:
        raise Unauthorized("admin_key_required", "Send the clinic's key in the X-Admin-Key header.")


def verified_phone(
    db: Db, now: Now, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> str | None:
    return phone_for_token(db, credentials.credentials, now) if credentials else None


VerifiedPhone = Annotated[str | None, Depends(verified_phone)]


def require_patient(patient_id: uuid.UUID, db: Db, by_clinic: ByClinic, phone: VerifiedPhone) -> uuid.UUID:
    patient = db.get(Patient, patient_id)
    if by_clinic or (phone and patient and patient.phone == phone):
        return patient_id
    raise Unauthorized(
        "login_required", "Log in with a code from POST /login/code to see this patient's appointments."
    )
