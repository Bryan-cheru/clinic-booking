import uuid

from fastapi import APIRouter

from app.deps import ByClinic, Db, Now
from app.schemas import AppointmentOut, BookIn, CancelIn, RescheduleIn
from app.services import booking

router = APIRouter(prefix="/appointments", tags=["Appointments"])


@router.post("", status_code=201)
def book(body: BookIn, db: Db, now: Now) -> AppointmentOut:
    """Book a free slot. No login needed."""
    return AppointmentOut.of(
        booking.book(db, body.doctor_id, body.starts_at, body.patient_name, body.patient_phone, now)
    )


@router.patch("/{appointment_id}/cancel")
def cancel(
    appointment_id: uuid.UUID, body: CancelIn, db: Db, now: Now, by_clinic: ByClinic
) -> AppointmentOut:
    """Cancel and free the slot. Patients can do this up to 2 hours before; the clinic at any time."""
    return AppointmentOut.of(booking.cancel(db, appointment_id, body.reason, by_clinic, now))


@router.patch("/{appointment_id}/reschedule")
def reschedule(
    appointment_id: uuid.UUID, body: RescheduleIn, db: Db, now: Now, by_clinic: ByClinic
) -> AppointmentOut:
    """Move to a new slot. If the new slot is not available, the old one is kept."""
    return AppointmentOut.of(
        booking.reschedule(db, appointment_id, body.starts_at, body.doctor_id, by_clinic, now)
    )
