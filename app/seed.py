"""Adds the clinic's five doctors if there are none. Safe to run on every start."""

from datetime import time

from sqlalchemy import select, text

from app.db import SessionLocal
from app.models import Doctor, WorkingHours

MORNING = (time(8), time(13))
AFTERNOON = (time(14), time(17))
WEEKDAYS = range(5)
DOCTORS = [
    ("Dr. Amina Yusuf", "General practice", [(d, *h) for d in WEEKDAYS for h in (MORNING, AFTERNOON)]),
    ("Dr. Peter Otieno", "General practice", [(d, *h) for d in WEEKDAYS for h in (MORNING, AFTERNOON)]),
    ("Dr. Grace Wanjiru", "Paediatrics", [(d, *MORNING) for d in range(6)]),
    ("Dr. Samuel Kiptoo", "Eye care", [(d, *AFTERNOON) for d in WEEKDAYS]),
    ("Dr. Lucy Muthoni", "Dental", [(d, time(9), time(15, 30)) for d in (0, 2, 4)]),
]


def seed() -> None:
    with SessionLocal() as db:
        # Two copies starting together must not both add doctors.
        db.execute(text("select pg_advisory_xact_lock(1)"))
        if db.scalar(select(Doctor.id).limit(1)):
            return
        for name, specialty, hours in DOCTORS:
            doctor = Doctor(name=name, specialty=specialty)
            db.add(doctor)
            db.flush()
            db.add_all(
                WorkingHours(doctor_id=doctor.id, weekday=d, start_time=s, end_time=e) for d, s, e in hours
            )
        db.commit()


if __name__ == "__main__":
    seed()
