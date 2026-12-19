import uuid
from datetime import datetime, time

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

BOOKED = "booked"
CANCELLED = "cancelled"
MISSED = "missed"

# The patient has to be told about a change the clinic made.
TO_SEND = "to_send"
SENT = "sent"
CONFIRMED = "confirmed"


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    specialty: Mapped[str] = mapped_column(String(120))


class WorkingHours(Base):
    __tablename__ = "working_hours"
    __table_args__ = (
        UniqueConstraint("doctor_id", "weekday", "start_time", name="uq_hours_start"),
        CheckConstraint("weekday between 0 and 6", name="ck_hours_weekday"),
        CheckConstraint("start_time < end_time", name="ck_hours_order"),
        CheckConstraint(
            "extract(minute from start_time) in (0, 30) and extract(minute from end_time) in (0, 30)"
            " and extract(second from start_time) = 0 and extract(second from end_time) = 0",
            name="ck_hours_half_hour",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    weekday: Mapped[int]  # 0 is Monday, as in Python
    start_time: Mapped[time]
    end_time: Mapped[time]


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(16), unique=True)
    # Since the clinic last cleared it.
    missed_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        # Only booked rows count, so cancelling frees the slot.
        Index(
            "uq_doctor_slot",
            "doctor_id",
            "starts_at",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
        Index(
            "uq_patient_slot",
            "patient_id",
            "starts_at",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
        Index("ix_needs_review", "starts_at", postgresql_where=text("needs_review")),
        CheckConstraint("status in ('booked', 'cancelled', 'missed')", name="ck_appointment_status"),
        CheckConstraint("notice in ('to_send', 'sent', 'confirmed')", name="ck_appointment_notice"),
        CheckConstraint(
            "(status = 'cancelled') = (cancel_reason is not null and cancelled_at is not null"
            " and cancelled_by is not null)",
            name="ck_appointment_cancel_details",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"))
    patient_name: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(10), default=BOOKED)
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    # Set while a late cancellation waits for a supervisor. The slot stays taken.
    cancel_requested_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    cancelled_by: Mapped[str | None] = mapped_column(String(10))
    notice: Mapped[str | None] = mapped_column(String(10))
    needs_review: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    doctor: Mapped[Doctor] = relationship(lazy="joined", innerjoin=True)
    patient: Mapped[Patient] = relationship()


class LoginCode(Base):
    __tablename__ = "login_codes"
    __table_args__ = (Index("ix_login_codes_phone", "phone", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(16))
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class PatientSession(Base):
    __tablename__ = "patient_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    phone: Mapped[str] = mapped_column(String(16))
    expires_at: Mapped[datetime]
