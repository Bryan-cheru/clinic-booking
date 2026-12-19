from fastapi import APIRouter, Depends

from app.deps import Db, Now, require_clinic
from app.schemas import AppointmentOut, HoursChangedOut, HoursIn
from app.services import booking, scheduling

router = APIRouter(prefix="/admin", tags=["Clinic staff"], dependencies=[Depends(require_clinic)])


@router.put("/doctors/{doctor_id}/working-hours")
def set_working_hours(doctor_id: int, body: list[HoursIn], db: Db, now: Now) -> HoursChangedOut:
    """Replace a doctor's weekly hours. Returns the bookings that no longer fit."""
    affected = scheduling.replace_hours(
        db, doctor_id, [(h.weekday, h.start_time, h.end_time) for h in body], now
    )
    return HoursChangedOut(hours=body, needs_review=[AppointmentOut.of(a) for a in affected])


@router.get("/appointments/needs-review")
def needs_review(db: Db, now: Now) -> list[AppointmentOut]:
    """Bookings left outside a doctor's hours, to be moved or cancelled."""
    return [AppointmentOut.of(a) for a in booking.needing_review(db, now)]
