import re
import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.config import SLOT_MINUTES, settings
from app.models import BOOKED, Appointment


def normalise_phone(value: str) -> str:
    """0712 345 678, 254712345678 and +254712345678 are the same patient."""
    digits = re.sub(r"[\s()-]", "", value)
    if re.fullmatch(r"0[17]\d{8}", digits):
        return "+254" + digits[1:]
    if re.fullmatch(r"254[17]\d{8}", digits):
        return "+" + digits
    if re.fullmatch(r"\+[1-9]\d{7,14}", digits):
        return digits
    raise ValueError("phone must be a Kenyan number such as 0712345678, or start with + and a country code")


Phone = Annotated[str, StringConstraints(max_length=30), AfterValidator(normalise_phone)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
StartsAt = Annotated[
    AwareDatetime, Field(description="Must include an offset", examples=["2027-01-11T09:00:00+03:00"])
]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BookIn(Body):
    doctor_id: int = Field(ge=1, le=2**31 - 1)
    starts_at: StartsAt
    patient_name: Name
    patient_phone: Phone


class CancelIn(Body):
    reason: Reason


class RescheduleIn(Body):
    starts_at: StartsAt
    doctor_id: int | None = Field(None, ge=1, le=2**31 - 1, description="Clinic only: move to another doctor")


class CancelDecisionIn(Body):
    approve: bool


class HoursIn(Body):
    weekday: int = Field(ge=0, le=6, description="0 is Monday")
    start_time: time
    end_time: time


class CodeRequestIn(Body):
    phone: Phone


class CodeVerifyIn(Body):
    phone: Phone
    code: str = Field(pattern=r"^\d{6}$")


class DoctorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    specialty: str


class SlotOut(BaseModel):
    starts_at: datetime
    ends_at: datetime


class AvailabilityOut(BaseModel):
    doctor_id: int
    date: date
    timezone: str
    slots: list[SlotOut]


class AppointmentOut(BaseModel):
    id: uuid.UUID
    doctor_id: int
    doctor_name: str
    patient_id: uuid.UUID
    patient_name: str
    starts_at: datetime
    ends_at: datetime
    status: str
    cancel_reason: str | None
    cancel_requested: bool
    needs_review: bool
    notice: str | None

    @classmethod
    def of(cls, a: Appointment) -> "AppointmentOut":
        starts_at = a.starts_at.astimezone(settings.tz)
        return cls(
            id=a.id,
            doctor_id=a.doctor_id,
            doctor_name=a.doctor.name,
            patient_id=a.patient_id,
            patient_name=a.patient_name,
            starts_at=starts_at,
            ends_at=starts_at + timedelta(minutes=SLOT_MINUTES),
            status=a.status,
            cancel_reason=a.cancel_reason,
            cancel_requested=a.status == BOOKED and a.cancel_requested_at is not None,
            needs_review=a.needs_review,
            notice=a.notice,
        )


class FrontDeskOut(AppointmentOut):
    """What a supervisor needs to call the patient."""

    patient_phone: str
    missed_before: int

    @classmethod
    def of(cls, a: Appointment) -> "FrontDeskOut":
        return cls(
            **AppointmentOut.of(a).model_dump(),
            patient_phone=a.patient.phone,
            missed_before=a.patient.missed_count,
        )


class HoursChangedOut(BaseModel):
    hours: list[HoursIn]
    needs_review: list[AppointmentOut]


class CodeRequestOut(BaseModel):
    message: str
    demo_code: str | None = None


class SessionOut(BaseModel):
    token: str
    phone: str
    patient_id: uuid.UUID | None
    expires_at: datetime


class ErrorOut(BaseModel):
    code: str
    message: str
