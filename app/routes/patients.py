import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.config import settings
from app.deps import Db, Now, require_patient
from app.models import Patient
from app.schemas import AppointmentOut, CodeRequestIn, CodeRequestOut, CodeVerifyIn, SessionOut
from app.services import booking, login

router = APIRouter(tags=["Patients"])


@router.post("/login/code", status_code=202, response_model_exclude_none=True)
def request_code(body: CodeRequestIn, db: Db, now: Now) -> CodeRequestOut:
    """Ask for a one-time code for a phone number."""
    code = login.request_code(db, body.phone, now)
    return CodeRequestOut(
        message="The code works for 5 minutes.",
        demo_code=code if settings.demo_mode else None,
    )


@router.post("/login/verify")
def verify_code(body: CodeVerifyIn, db: Db, now: Now) -> SessionOut:
    token, session = login.verify_code(db, body.phone, body.code, now)
    patient_id = db.scalar(select(Patient.id).where(Patient.phone == session.phone))
    return SessionOut(token=token, phone=session.phone, patient_id=patient_id, expires_at=session.expires_at)


@router.get("/patients/{patient_id}/appointments")
def upcoming(
    patient_id: Annotated[uuid.UUID, Depends(require_patient)], db: Db, now: Now
) -> list[AppointmentOut]:
    """Upcoming appointments, soonest first."""
    return [AppointmentOut.of(a) for a in booking.upcoming_for_patient(db, patient_id, now)]
