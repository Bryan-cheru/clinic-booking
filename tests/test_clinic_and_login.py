from tests.conftest import ADMIN, at
from tests.test_booking import error

MORNINGS = [{"weekday": 0, "start_time": "08:00", "end_time": "10:30"}]


def test_changing_hours_keeps_bookings_and_flags_those_outside(client, book, free):
    inside, outside = book("10:00").json()["id"], book("10:30").json()["id"]
    response = client.put("/admin/doctors/1/working-hours", json=MORNINGS, headers=ADMIN)
    assert [a["id"] for a in response.json()["needs_review"]] == [outside]
    assert response.json()["needs_review"][0]["status"] == "booked"
    assert free() == ["08:00", "08:30", "09:00", "09:30"]

    def flagged():
        return [a["id"] for a in client.get("/admin/appointments/needs-review", headers=ADMIN).json()]

    assert flagged() == [outside] and inside not in flagged()
    move = {"starts_at": at("10:30"), "doctor_id": 2}
    assert client.patch(f"/appointments/{outside}/reschedule", json=move, headers=ADMIN).status_code == 200
    assert flagged() == []


def test_bad_hours_change_nothing(client, free):
    url = "/admin/doctors/1/working-hours"
    before = free()
    for start, end in (("08:00", "08:00"), ("08:10", "12:00"), ("12:00", "08:00")):
        body = [{"weekday": 0, "start_time": start, "end_time": end}]
        assert error(client.put(url, json=body, headers=ADMIN)) == (422, "bad_hours")
    overlapping = MORNINGS + [{"weekday": 0, "start_time": "10:00", "end_time": "12:00"}]
    assert error(client.put(url, json=overlapping, headers=ADMIN)) == (422, "bad_hours")
    assert free() == before


def test_clinic_endpoints_need_the_key(client):
    assert error(client.get("/admin/appointments/needs-review")) == (401, "admin_key_required")
    assert error(client.put("/admin/doctors/1/working-hours", json=[])) == (401, "admin_key_required")


def login(client, phone="0712345678"):
    code = client.post("/login/code", json={"phone": phone}).json()["demo_code"]
    return client.post("/login/verify", json={"phone": phone, "code": code})


def test_patient_sees_own_upcoming_appointments_in_order(client, book, clock):
    patient_id = book("15:00").json()["patient_id"]
    book("08:00")
    book("11:00", doctor_id=2)
    other = book("12:00", phone="0722000000").json()["patient_id"]
    url = f"/patients/{patient_id}/appointments"
    assert error(client.get(url)) == (401, "login_required")

    clock.set("08:05")
    headers = {"Authorization": f"Bearer {login(client).json()['token']}"}
    assert [a["starts_at"] for a in client.get(url, headers=headers).json()] == [at("11:00"), at("15:00")]
    assert error(client.get(f"/patients/{other}/appointments", headers=headers)) == (401, "login_required")
    clock.set("09:06")
    assert error(client.get(url, headers=headers)) == (401, "login_required")  # session expired


def test_login_code_works_once_and_expires(client, book, clock):
    book()
    phone = {"phone": "0712345678"}
    code = client.post("/login/code", json=phone).json()["demo_code"]
    assert client.post("/login/verify", json=phone | {"code": code}).status_code == 200
    assert error(client.post("/login/verify", json=phone | {"code": code})) == (401, "wrong_code")
    code = client.post("/login/code", json=phone).json()["demo_code"]
    clock.set("07:06")
    assert error(client.post("/login/verify", json=phone | {"code": code})) == (401, "wrong_code")


def test_login_code_cannot_be_guessed(client, book):
    book()
    phone = {"phone": "0712345678"}
    code = client.post("/login/code", json=phone).json()["demo_code"]
    wrong = f"{(int(code) + 1) % 10**6:06d}"
    for _ in range(5):
        assert error(client.post("/login/verify", json=phone | {"code": wrong})) == (401, "wrong_code")
    assert error(client.post("/login/verify", json=phone | {"code": code})) == (401, "wrong_code")
    for _ in range(4):
        assert client.post("/login/code", json=phone).status_code == 202
    assert error(client.post("/login/code", json=phone)) == (429, "too_many_codes")


def test_codes_are_not_returned_outside_demo_mode(client, monkeypatch):
    monkeypatch.setattr("app.config.settings.demo_mode", False)
    response = client.post("/login/code", json={"phone": "0712345678"})
    assert error(response) == (503, "sms_not_configured")
    assert "demo_code" not in response.text


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
