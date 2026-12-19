"""What supervisors do: the day's list, late cancellations, notices and missed appointments."""

import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.errors import Conflict, NotFound
from app.models import BOOKED, MISSED, SENT, TO_SEND, Appointment, Patient
from app.services.booking import check_booked, commit, get_locked, not_found, release


def day_list(db: Session, day: date) -> list[Appointment]:
    """Every booked appointment on a clinic day, for the front desk."""
    start = datetime.combine(day, time.min, settings.tz)
    end = datetime.combine(day + timedelta(days=1), time.min, settings.tz)
    return list(
        db.scalars(
            select(Appointment)
            .where(Appointment.status == BOOKED, Appointment.starts_at >= start, Appointment.starts_at < end)
            .options(joinedload(Appointment.patient))
            .order_by(Appointment.starts_at, Appointment.doctor_id)
        )
    )


def upcoming(db: Session, now: datetime, *conditions) -> list[Appointment]:
    return list(
        db.scalars(
            select(Appointment)
            .where(Appointment.starts_at > now, *conditions)
            .options(joinedload(Appointment.patient))
            .order_by(Appointment.starts_at)
        )
    )


def needing_review(db: Session, now: datetime) -> list[Appointment]:
    return upcoming(db, now, Appointment.needs_review)


def cancel_requests(db: Session, now: datetime) -> list[Appointment]:
    return upcoming(db, now, Appointment.status == BOOKED, Appointment.cancel_requested_at.is_not(None))


def decide_cancellation(db: Session, appointment_id: uuid.UUID, approve: bool, now: datetime) -> Appointment:
    appointment = get_locked(db, appointment_id)
    check_booked(appointment)
    if appointment.cancel_requested_at is None:
        raise Conflict("no_request", "The patient has not asked to cancel this appointment.")
    if approve:
        release(appointment, "patient", now)
    else:
        appointment.cancel_requested_at = appointment.cancel_reason = None
    appointment.notice = TO_SEND
    commit(db)
    return appointment


def unconfirmed_notices(db: Session, now: datetime) -> list[Appointment]:
    return upcoming(db, now, Appointment.notice.in_([TO_SEND, SENT]))


def mark_notice_sent(db: Session, appointment_id: uuid.UUID) -> Appointment:
    appointment = get_locked(db, appointment_id)
    if appointment.notice != TO_SEND:
        raise Conflict("no_notice", "There is no notice waiting to be sent for this appointment.")
    appointment.notice = SENT
    commit(db)
    return appointment


def mark_missed(db: Session, appointment_id: uuid.UUID, now: datetime) -> Appointment:
    found = db.get(Appointment, appointment_id)
    if found is None:
        raise not_found(appointment_id)
    lock_patient(db, found.patient_id)
    appointment = get_locked(db, appointment_id)
    if appointment.status != BOOKED:
        raise Conflict("not_booked", f"This appointment is already {appointment.status}.")
    if appointment.starts_at > now:
        raise Conflict("not_started", "An appointment can be marked as missed only after it starts.")
    appointment.status = MISSED
    appointment.needs_review = False
    db.get(Patient, appointment.patient_id, populate_existing=True).missed_count += 1
    commit(db)
    return appointment


def allow_booking(db: Session, patient_id: uuid.UUID) -> None:
    """The patient has talked to the clinic, so the count starts again."""
    lock_patient(db, patient_id)
    patient = db.get(Patient, patient_id, populate_existing=True)
    if patient is None:
        raise NotFound("patient_not_found", f"There is no patient with id {patient_id}.")
    patient.missed_count = 0
    commit(db)


def lock_patient(db: Session, patient_id: uuid.UUID) -> None:
    """Two missed appointments marked at once must both be counted."""
    db.execute(select(Patient.id).where(Patient.id == patient_id).with_for_update(key_share=True))
