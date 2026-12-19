import uuid
from datetime import date

from fastapi import APIRouter, Depends

from app.deps import Db, Now, require_clinic
from app.schemas import AppointmentOut, CancelDecisionIn, FrontDeskOut, HoursChangedOut, HoursIn
from app.services import frontdesk, scheduling

router = APIRouter(prefix="/admin", tags=["Supervisors"], dependencies=[Depends(require_clinic)])


@router.put("/doctors/{doctor_id}/working-hours")
def set_working_hours(doctor_id: int, body: list[HoursIn], db: Db, now: Now) -> HoursChangedOut:
    """Replace a doctor's weekly hours. Returns the bookings that no longer fit."""
    affected = scheduling.replace_hours(
        db, doctor_id, [(h.weekday, h.start_time, h.end_time) for h in body], now
    )
    return HoursChangedOut(hours=body, needs_review=[AppointmentOut.of(a) for a in affected])


@router.get("/appointments")
def day_list(date: date, db: Db) -> list[FrontDeskOut]:
    """The day's booked appointments for all doctors, in time order, with each patient's missed count."""
    return [FrontDeskOut.of(a) for a in frontdesk.day_list(db, date)]


@router.get("/appointments/needs-review")
def needs_review(db: Db, now: Now) -> list[FrontDeskOut]:
    """Bookings left outside a doctor's hours, to be moved or cancelled."""
    return [FrontDeskOut.of(a) for a in frontdesk.needing_review(db, now)]


@router.get("/appointments/cancel-requests")
def cancel_requests(db: Db, now: Now) -> list[FrontDeskOut]:
    """Late cancellations on hold."""
    return [FrontDeskOut.of(a) for a in frontdesk.cancel_requests(db, now)]


@router.patch("/appointments/{appointment_id}/cancel-request")
def decide_cancellation(
    appointment_id: uuid.UUID, body: CancelDecisionIn, db: Db, now: Now
) -> AppointmentOut:
    """Approve a late cancellation, which frees the slot, or decline it, which keeps the booking."""
    return AppointmentOut.of(frontdesk.decide_cancellation(db, appointment_id, body.approve, now))


@router.get("/appointments/notices")
def unconfirmed_notices(db: Db, now: Now) -> list[FrontDeskOut]:
    """Patients who still have to be told of a change (`to_send`) or have not confirmed it (`sent`)."""
    return [FrontDeskOut.of(a) for a in frontdesk.unconfirmed_notices(db, now)]


@router.patch("/appointments/{appointment_id}/notice-sent")
def mark_notice_sent(appointment_id: uuid.UUID, db: Db) -> AppointmentOut:
    """The patient has been sent a message. Call them if they do not confirm."""
    return AppointmentOut.of(frontdesk.mark_notice_sent(db, appointment_id))


@router.patch("/appointments/{appointment_id}/missed")
def mark_missed(appointment_id: uuid.UUID, db: Db, now: Now) -> AppointmentOut:
    """The patient did not come. After three, they must talk to the clinic before booking again."""
    return AppointmentOut.of(frontdesk.mark_missed(db, appointment_id, now))


@router.post("/patients/{patient_id}/allow-booking", status_code=204)
def allow_booking(patient_id: uuid.UUID, db: Db) -> None:
    """Use after the patient has confirmed they will come. Their missed count starts again."""
    frontdesk.allow_booking(db, patient_id)
