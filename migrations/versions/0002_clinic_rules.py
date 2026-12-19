"""missed appointments, late cancellations, notices and phone sessions"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "patients", sa.Column("missed_count", sa.Integer(), server_default=sa.text("0"), nullable=False)
    )
    op.drop_column("patients", "phone_verified_at")
    op.add_column("appointments", sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("appointments", sa.Column("notice", sa.String(length=10), nullable=True))
    op.drop_constraint("ck_appointment_status", "appointments", type_="check")
    op.create_check_constraint(
        "ck_appointment_status", "appointments", "status in ('booked', 'cancelled', 'missed')"
    )
    op.create_check_constraint(
        "ck_appointment_notice", "appointments", "notice in ('to_send', 'sent', 'confirmed')"
    )
    # Sessions last an hour, so patients just log in again.
    op.execute("delete from patient_sessions")
    op.drop_column("patient_sessions", "patient_id")
    op.add_column("patient_sessions", sa.Column("phone", sa.String(length=16), nullable=False))


def downgrade() -> None:
    op.execute("delete from patient_sessions")
    op.drop_column("patient_sessions", "phone")
    op.add_column(
        "patient_sessions", sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patients.id"), nullable=False)
    )
    op.execute("delete from appointments where status = 'missed'")
    op.drop_constraint("ck_appointment_notice", "appointments", type_="check")
    op.drop_constraint("ck_appointment_status", "appointments", type_="check")
    op.create_check_constraint("ck_appointment_status", "appointments", "status in ('booked', 'cancelled')")
    op.drop_column("appointments", "notice")
    op.drop_column("appointments", "cancel_requested_at")
    op.add_column("patients", sa.Column("phone_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_column("patients", "missed_count")
