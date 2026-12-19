"""Working hours and the slots they produce."""

import logging
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import SLOT_MINUTES, settings
from app.errors import Invalid, NotFound
from app.models import BOOKED, TO_SEND, Appointment, Doctor, WorkingHours

log = logging.getLogger("clinic")
SLOT = timedelta(minutes=SLOT_MINUTES)


def get_doctor(db: Session, doctor_id: int) -> Doctor:
    doctor = db.get(Doctor, doctor_id)
    if doctor is None:
        raise NotFound("doctor_not_found", f"There is no doctor with id {doctor_id}.")
    return doctor


def lock_doctors(db: Session, *doctor_ids: int) -> None:
    """Bookings and hour changes for a doctor run one at a time. The fixed order prevents deadlocks."""
    for doctor_id in sorted(set(doctor_ids)):
        if db.scalar(select(Doctor.id).where(Doctor.id == doctor_id).with_for_update(key_share=True)) is None:
            raise NotFound("doctor_not_found", f"There is no doctor with id {doctor_id}.")


def slots_for_day(db: Session, doctor_id: int, day: date) -> list[datetime]:
    """Every slot the doctor works on that clinic day, booked or not."""
    hours = db.scalars(
        select(WorkingHours)
        .where(WorkingHours.doctor_id == doctor_id, WorkingHours.weekday == day.weekday())
        .order_by(WorkingHours.start_time)
    )
    slots = []
    for row in hours:
        start = datetime.combine(day, row.start_time, settings.tz)
        end = datetime.combine(day, row.end_time, settings.tz)
        while start + SLOT <= end:
            slots.append(start)
            start += SLOT
    return slots


def free_slots(db: Session, doctor_id: int, day: date, now: datetime) -> list[datetime]:
    get_doctor(db, doctor_id)
    slots = slots_for_day(db, doctor_id, day)
    if not slots:
        return []
    taken = set(
        db.scalars(
            select(Appointment.starts_at).where(
                Appointment.doctor_id == doctor_id,
                Appointment.status == BOOKED,
                Appointment.starts_at.between(slots[0], slots[-1]),
            )
        )
    )
    earliest = now + timedelta(minutes=settings.min_notice_minutes)
    return [slot for slot in slots if slot >= earliest and slot not in taken]


def check_slot(db: Session, doctor_id: int, starts_at: datetime, now: datetime) -> None:
    """Everything about a slot except whether someone already has it."""
    if starts_at <= now:
        raise Invalid("in_the_past", "That time has already passed.")
    if starts_at < now + timedelta(minutes=settings.min_notice_minutes):
        raise Invalid("too_soon", f"Book at least {settings.min_notice_minutes} minutes ahead.")
    if starts_at.minute % SLOT_MINUTES or starts_at.second or starts_at.microsecond:
        raise Invalid("not_a_slot", "Appointments start on the hour or half hour.")
    local = starts_at.astimezone(settings.tz)
    if local not in slots_for_day(db, doctor_id, local.date()):
        raise Invalid("outside_working_hours", "The doctor does not work at that time.")


def replace_hours(
    db: Session, doctor_id: int, hours: Iterable[tuple[int, time, time]], now: datetime
) -> list[Appointment]:
    """Sets the weekly hours. Bookings are kept; those that no longer fit are flagged and returned."""
    hours = sorted(hours)
    for _, start, end in hours:
        if any(t.tzinfo or t.minute % SLOT_MINUTES or t.second or t.microsecond for t in (start, end)):
            raise Invalid("bad_hours", "Working hours start and end on the hour or half hour.")
        if start >= end:
            raise Invalid("bad_hours", "Working hours must end after they start.")
    for (day_a, _, end_a), (day_b, start_b, _) in zip(hours, hours[1:], strict=False):
        if day_a == day_b and start_b < end_a:
            raise Invalid("bad_hours", "Working hours on the same day must not overlap.")

    lock_doctors(db, doctor_id)
    db.execute(delete(WorkingHours).where(WorkingHours.doctor_id == doctor_id))
    db.add_all(WorkingHours(doctor_id=doctor_id, weekday=d, start_time=s, end_time=e) for d, s, e in hours)
    db.flush()

    upcoming = db.scalars(
        select(Appointment)
        .where(Appointment.doctor_id == doctor_id, Appointment.status == BOOKED, Appointment.starts_at > now)
        .order_by(Appointment.starts_at)
    ).all()
    for appointment in upcoming:
        local = appointment.starts_at.astimezone(settings.tz)
        outside = not any(d == local.weekday() and s <= local.time() < e for d, s, e in hours)
        if outside != appointment.needs_review:
            appointment.needs_review = outside
            appointment.notice = TO_SEND
    db.commit()
    affected = [a for a in upcoming if a.needs_review]
    if affected:
        log.warning("doctor %s: %s appointments need review after an hours change", doctor_id, len(affected))
    return affected
