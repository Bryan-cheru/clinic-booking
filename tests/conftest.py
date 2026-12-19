import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql://localhost/clinic_test")
os.environ["ADMIN_KEY"] = "test-key"
os.environ["DEMO_MODE"] = "true"

from datetime import datetime, time  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.deps import get_now  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Doctor, WorkingHours  # noqa: E402

ADMIN = {"X-Admin-Key": "test-key"}
MONDAY = "2027-01-11"


def at(clock: str, day: str = MONDAY) -> str:
    return f"{day}T{clock}:00+03:00"


class Clock:
    """The time the API believes it is. Tests start on Monday at 07:00 in Nairobi."""

    def __init__(self):
        self.set("07:00")

    def set(self, clock: str, day: str = MONDAY) -> None:
        self.now = datetime.fromisoformat(at(clock, day))


@pytest.fixture(scope="session", autouse=True)
def schema():
    # The tests empty every table, so refuse to run against anything else.
    assert engine.url.database.endswith("_test"), "tests need a database whose name ends in _test"
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def doctors(schema):
    """Doctors 1 and 2 work Monday to Friday, 08:00-13:00 and 14:00-17:00."""
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with SessionLocal() as db:
        db.execute(text(f"truncate {tables} restart identity"))
        for name in ("Dr. One", "Dr. Two"):
            doctor = Doctor(name=name, specialty="General practice")
            db.add(doctor)
            db.flush()
            for day in range(5):
                for start, end in ((time(8), time(13)), (time(14), time(17))):
                    db.add(WorkingHours(doctor_id=doctor.id, weekday=day, start_time=start, end_time=end))
        db.commit()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(clock):
    app.dependency_overrides[get_now] = lambda: clock.now
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def book(client):
    def _book(clock="10:00", doctor_id=1, phone="0712345678", name="Jane Wambui", day=MONDAY):
        return client.post(
            "/appointments",
            json={
                "doctor_id": doctor_id,
                "starts_at": at(clock, day),
                "patient_name": name,
                "patient_phone": phone,
            },
        )

    return _book


@pytest.fixture
def free(client):
    def _free(doctor_id=1, day=MONDAY) -> list[str]:
        slots = client.get(f"/doctors/{doctor_id}/availability", params={"date": day}).json()["slots"]
        return [slot["starts_at"][11:16] for slot in slots]

    return _free


__all__ = ["ADMIN", "MONDAY", "at", "settings"]
