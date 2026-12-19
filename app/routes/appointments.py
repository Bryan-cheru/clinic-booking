import uuid

from fastapi import APIRouter, Response

from app.deps import ByClinic, Db, Now, VerifiedPhone
from app.errors import Unauthorized
from app.models import BOOKED
from app.schemas import AppointmentOut, BookIn, CancelIn, RescheduleIn
from app.services import booking

router = APIRouter(prefix="/appointments", tags=["Appointments"])


@router.post("", status_code=201)
def book(body: BookIn, db: Db, now: Now, by_clinic: ByClinic, phone: VerifiedPhone) -> AppointmentOut:
    """Book a free slot. No account needed, but the phone number must be verified with a one-time code."""
    if not by_clinic and phone != body.patient_phone:
        raise Unauthorized(
            "verify_phone",
            "Verify this phone number first: POST /login/code, then /login/verify, and send the token.",
        )
    return AppointmentOut.of(
        booking.book(
            db, body.doctor_id, body.starts_at, body.patient_name, body.patient_phone, by_clinic, now
        )
    )


@router.patch("/{appointment_id}/cancel", responses={202: {"model": AppointmentOut}})
def cancel(
    appointment_id: uuid.UUID, body: CancelIn, response: Response, db: Db, now: Now, by_clinic: ByClinic
) -> AppointmentOut:
    """Cancel and free the slot. Less than 3 hours before, the booking is put on hold instead (202) until a
    supervisor approves."""
    appointment = booking.cancel(db, appointment_id, body.reason, by_clinic, now)
    if appointment.status == BOOKED:
        response.status_code = 202
    return AppointmentOut.of(appointment)


@router.patch("/{appointment_id}/confirm-notice")
def confirm_notice(appointment_id: uuid.UUID, db: Db) -> AppointmentOut:
    """The patient confirms they know about a change the clinic made."""
    return AppointmentOut.of(booking.confirm_notice(db, appointment_id))


@router.patch("/{appointment_id}/reschedule")
def reschedule(
    appointment_id: uuid.UUID, body: RescheduleIn, db: Db, now: Now, by_clinic: ByClinic
) -> AppointmentOut:
    """Move to a new slot. If the new slot is not available, the old one is kept."""
    return AppointmentOut.of(
        booking.reschedule(db, appointment_id, body.starts_at, body.doctor_id, by_clinic, now)
    )
