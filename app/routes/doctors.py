from datetime import date, timedelta

from fastapi import APIRouter
from sqlalchemy import select

from app.config import SLOT_MINUTES, settings
from app.deps import Db, Now
from app.models import Doctor
from app.schemas import AvailabilityOut, DoctorOut, SlotOut
from app.services import scheduling

router = APIRouter(prefix="/doctors", tags=["Doctors"])


@router.get("", response_model=list[DoctorOut])
def list_doctors(db: Db):
    return db.scalars(select(Doctor).order_by(Doctor.id))


@router.get("/{doctor_id}/availability")
def availability(doctor_id: int, date: date, db: Db, now: Now) -> AvailabilityOut:
    """Free 30-minute slots on a clinic day."""
    slots = scheduling.free_slots(db, doctor_id, date, now)
    length = timedelta(minutes=SLOT_MINUTES)
    return AvailabilityOut(
        doctor_id=doctor_id,
        date=date,
        timezone=settings.timezone,
        slots=[SlotOut(starts_at=s, ends_at=s + length) for s in slots],
    )
