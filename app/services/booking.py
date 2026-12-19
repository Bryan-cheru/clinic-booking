"""Booking, cancelling and rescheduling."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import Conflict, NotFound, Unauthorized
from app.models import BOOKED, CANCELLED, CONFIRMED, MISSED, TO_SEND, Appointment, Patient
from app.services.scheduling import check_slot, lock_doctors

SLOT_TAKEN = ("slot_taken", "That slot has just been taken. Please choose another.")
PATIENT_BUSY = ("patient_busy", "This phone number already has an appointment at that time.")


def book(
    db: Session, doctor_id: int, starts_at: datetime, name: str, phone: str, by_clinic: bool, now: datetime
) -> Appointment:
    lock_doctors(db, doctor_id)
    check_slot(db, doctor_id, starts_at, now)
    check_slot_free(db, doctor_id, starts_at)
    patient_id = find_or_create_patient(db, name, phone)
    if not by_clinic:
        check_missed(db, patient_id)
    check_patient_free(db, patient_id, starts_at)

    appointment = Appointment(
        doctor_id=doctor_id, patient_id=patient_id, patient_name=name, starts_at=starts_at, status=BOOKED
    )
    db.add(appointment)
    commit(db)
    return appointment


def cancel(
    db: Session, appointment_id: uuid.UUID, reason: str, by_clinic: bool, now: datetime
) -> Appointment:
    """Patients cancel freely until the cutoff. After it, a supervisor has to approve."""
    appointment = get_locked(db, appointment_id)
    check_booked(appointment)
    if not by_clinic and appointment.starts_at <= now:
        raise Conflict("already_started", "This appointment has already started. Please contact the clinic.")
    if not by_clinic and is_late(appointment, now):
        if appointment.cancel_requested_at:
            raise Conflict("already_requested", "The clinic already has your request to cancel.")
        appointment.cancel_requested_at = now
        appointment.cancel_reason = reason
    else:
        appointment.cancel_reason = reason
        release(appointment, "clinic" if by_clinic else "patient", now)
        appointment.notice = TO_SEND if by_clinic else None
    commit(db)
    return appointment


def release(appointment: Appointment, cancelled_by: str, now: datetime) -> None:
    appointment.status = CANCELLED
    appointment.cancelled_at = now
    appointment.cancelled_by = cancelled_by
    appointment.needs_review = False


def reschedule(
    db: Session,
    appointment_id: uuid.UUID,
    starts_at: datetime,
    doctor_id: int | None,
    by_clinic: bool,
    now: datetime,
) -> Appointment:
    found = db.get(Appointment, appointment_id)
    if found is None:
        raise not_found(appointment_id)
    old_doctor_id, patient_id = found.doctor_id, found.patient_id
    new_doctor_id = doctor_id or old_doctor_id
    if new_doctor_id != old_doctor_id and not by_clinic:
        raise Unauthorized("clinic_only", "Only the clinic can move an appointment to another doctor.")

    # Same order as book(): doctors first, then the appointment.
    lock_doctors(db, old_doctor_id, new_doctor_id)
    appointment = get_locked(db, appointment_id)
    check_booked(appointment)
    if not by_clinic and is_late(appointment, now):
        raise Conflict(
            "past_cutoff",
            f"Appointments can be moved up to {settings.cancel_cutoff_minutes // 60} hours before."
            " Please contact the clinic.",
        )
    if appointment.starts_at == starts_at and appointment.doctor_id == new_doctor_id:
        raise Conflict("same_slot", "The appointment is already at that time.")
    check_slot(db, new_doctor_id, starts_at, now)
    check_slot_free(db, new_doctor_id, starts_at)
    check_patient_free(db, patient_id, starts_at, ignore=appointment.id)

    # One UPDATE: the old slot is released only if the new one is won.
    appointment.starts_at = starts_at
    appointment.doctor_id = new_doctor_id
    appointment.needs_review = False
    appointment.cancel_requested_at = appointment.cancel_reason = None
    appointment.notice = TO_SEND if by_clinic else None
    commit(db)
    db.refresh(appointment)
    return appointment


def confirm_notice(db: Session, appointment_id: uuid.UUID) -> Appointment:
    """The patient has seen the change, or told the clinic so on the phone."""
    appointment = get_locked(db, appointment_id)
    if appointment.notice is None:
        raise Conflict("no_notice", "There is no change to confirm for this appointment.")
    appointment.notice = CONFIRMED
    commit(db)
    return appointment


def upcoming_for_patient(db: Session, patient_id: uuid.UUID, now: datetime) -> list[Appointment]:
    return list(
        db.scalars(
            select(Appointment)
            .where(
                Appointment.patient_id == patient_id,
                Appointment.status == BOOKED,
                Appointment.starts_at > now,
            )
            .order_by(Appointment.starts_at)
        )
    )


def is_late(appointment: Appointment, now: datetime) -> bool:
    return appointment.starts_at - now < timedelta(minutes=settings.cancel_cutoff_minutes)


def check_booked(appointment: Appointment) -> None:
    if appointment.status == CANCELLED:
        raise Conflict("already_cancelled", "This appointment is already cancelled.")
    if appointment.status == MISSED:
        raise Conflict("already_missed", "This appointment was missed. Please book a new one.")


def check_missed(db: Session, patient_id: uuid.UUID) -> None:
    missed = db.scalar(select(Patient.missed_count).where(Patient.id == patient_id))
    if missed >= settings.missed_limit:
        raise Conflict(
            "confirm_with_clinic",
            f"This phone number has {missed} missed appointments."
            " Please contact the clinic before booking again.",
        )


def check_slot_free(db: Session, doctor_id: int, starts_at: datetime) -> None:
    if db.scalar(
        select(Appointment.id).where(
            Appointment.doctor_id == doctor_id,
            Appointment.starts_at == starts_at,
            Appointment.status == BOOKED,
        )
    ):
        raise Conflict(*SLOT_TAKEN)


def check_patient_free(
    db: Session, patient_id: uuid.UUID, starts_at: datetime, ignore: uuid.UUID | None = None
) -> None:
    clash = db.scalar(
        select(Appointment.id).where(
            Appointment.patient_id == patient_id,
            Appointment.starts_at == starts_at,
            Appointment.status == BOOKED,
        )
    )
    if clash and clash != ignore:
        raise Conflict(*PATIENT_BUSY)


def find_or_create_patient(db: Session, name: str, phone: str) -> uuid.UUID:
    db.execute(
        insert(Patient)
        .values(id=uuid.uuid4(), name=name, phone=phone)
        .on_conflict_do_nothing(index_elements=["phone"])
    )
    return db.scalar(select(Patient.id).where(Patient.phone == phone))


def get_locked(db: Session, appointment_id: uuid.UUID) -> Appointment:
    appointment = db.scalar(
        select(Appointment)
        .where(Appointment.id == appointment_id)
        .with_for_update(of=Appointment)
        .execution_options(populate_existing=True)
    )
    if appointment is None:
        raise not_found(appointment_id)
    return appointment


def not_found(appointment_id: uuid.UUID) -> NotFound:
    return NotFound("appointment_not_found", f"There is no appointment with id {appointment_id}.")


def commit(db: Session) -> None:
    """The unique indexes are the last guard, in case a check above is ever bypassed."""
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        constraint = error.orig.diag.constraint_name
        if constraint == "uq_doctor_slot":
            raise Conflict(*SLOT_TAKEN) from error
        if constraint == "uq_patient_slot":
            raise Conflict(*PATIENT_BUSY) from error
        raise
