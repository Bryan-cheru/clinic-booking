"""Booking, cancelling and rescheduling."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import Conflict, NotFound, Unauthorized
from app.models import BOOKED, CANCELLED, Appointment, Patient
from app.services.scheduling import check_slot, lock_doctors

SLOT_TAKEN = ("slot_taken", "That slot has just been taken. Please choose another.")
PATIENT_BUSY = ("patient_busy", "This phone number already has an appointment at that time.")


def book(
    db: Session, doctor_id: int, starts_at: datetime, name: str, phone: str, now: datetime
) -> Appointment:
    lock_doctors(db, doctor_id)
    check_slot(db, doctor_id, starts_at, now)
    check_slot_free(db, doctor_id, starts_at)
    patient_id = find_or_create_patient(db, name, phone)
    lock_patient(db, patient_id)
    check_patient_free(db, patient_id, starts_at)

    upcoming = db.scalar(
        select(func.count()).where(
            Appointment.patient_id == patient_id, Appointment.status == BOOKED, Appointment.starts_at > now
        )
    )
    if upcoming >= settings.max_upcoming_per_patient:
        raise Conflict(
            "too_many_bookings",
            f"A patient can have at most {settings.max_upcoming_per_patient} upcoming appointments.",
        )

    appointment = Appointment(
        doctor_id=doctor_id, patient_id=patient_id, patient_name=name, starts_at=starts_at, status=BOOKED
    )
    db.add(appointment)
    commit(db)
    return appointment


def cancel(
    db: Session, appointment_id: uuid.UUID, reason: str, by_clinic: bool, now: datetime
) -> Appointment:
    appointment = get_locked(db, appointment_id)
    if appointment.status == CANCELLED:
        raise Conflict("already_cancelled", "This appointment is already cancelled.")
    check_cutoff(appointment, by_clinic, now)

    appointment.status = CANCELLED
    appointment.cancel_reason = reason
    appointment.cancelled_at = now
    appointment.cancelled_by = "clinic" if by_clinic else "patient"
    appointment.needs_review = False
    commit(db)
    return appointment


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

    # Same order as book(): doctors, patient, appointment.
    lock_doctors(db, old_doctor_id, new_doctor_id)
    lock_patient(db, patient_id)
    appointment = get_locked(db, appointment_id)

    if appointment.status == CANCELLED:
        raise Conflict(
            "already_cancelled", "A cancelled appointment cannot be rescheduled. Please book again."
        )
    check_cutoff(appointment, by_clinic, now)
    if appointment.starts_at == starts_at and appointment.doctor_id == new_doctor_id:
        raise Conflict("same_slot", "The appointment is already at that time.")
    check_slot(db, new_doctor_id, starts_at, now)
    check_slot_free(db, new_doctor_id, starts_at)
    check_patient_free(db, patient_id, starts_at, ignore=appointment.id)

    # One UPDATE: the old slot is released only if the new one is won.
    appointment.starts_at = starts_at
    appointment.doctor_id = new_doctor_id
    appointment.needs_review = False
    commit(db)
    db.refresh(appointment)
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


def needing_review(db: Session, now: datetime) -> list[Appointment]:
    return list(
        db.scalars(
            select(Appointment)
            .where(Appointment.needs_review, Appointment.starts_at > now)
            .order_by(Appointment.starts_at)
        )
    )


def check_cutoff(appointment: Appointment, by_clinic: bool, now: datetime) -> None:
    if not by_clinic and appointment.starts_at - now < timedelta(minutes=settings.cancel_cutoff_minutes):
        raise Conflict(
            "past_cutoff",
            f"Changes close {settings.cancel_cutoff_minutes} minutes before the appointment."
            " Please contact the clinic.",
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


def lock_patient(db: Session, patient_id: uuid.UUID) -> None:
    """Without this, two bookings at once could both see two upcoming appointments and make four."""
    db.execute(select(Patient.id).where(Patient.id == patient_id).with_for_update(key_share=True))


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
