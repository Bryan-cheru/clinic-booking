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


def test_patients_confirm_changes_or_get_called(client, book):
    confirms, silent, untouched = (book(t).json()["id"] for t in ("10:30", "11:00", "10:00"))
    client.put("/admin/doctors/1/working-hours", json=MORNINGS, headers=ADMIN)

    def notices():
        found = client.get("/admin/appointments/notices", headers=ADMIN).json()
        assert {a["patient_phone"] for a in found} == {"+254712345678"}  # the supervisor has to call it
        return [(a["id"], a["notice"]) for a in found]

    def act(method_url):
        return client.patch(method_url, headers=ADMIN)

    assert notices() == [(confirms, "to_send"), (silent, "to_send")]
    for appointment_id in (confirms, silent):
        assert act(f"/admin/appointments/{appointment_id}/notice-sent").json()["notice"] == "sent"
    assert error(act(f"/admin/appointments/{silent}/notice-sent")) == (409, "no_notice")
    assert client.patch(f"/appointments/{confirms}/confirm-notice").json()["notice"] == "confirmed"
    assert notices() == [(silent, "sent")]  # the one to call
    assert error(client.patch(f"/appointments/{untouched}/confirm-notice")) == (409, "no_notice")

    # Moving it is another change, so the patient has to be told again.
    move = {"starts_at": at("10:30"), "doctor_id": 2}
    client.patch(f"/appointments/{confirms}/reschedule", json=move, headers=ADMIN)
    assert (confirms, "to_send") in notices()


def test_bad_hours_change_nothing(client, free):
    url = "/admin/doctors/1/working-hours"
    before = free()
    for start, end in (("08:00", "08:00"), ("08:10", "12:00"), ("12:00", "08:00")):
        body = [{"weekday": 0, "start_time": start, "end_time": end}]
        assert error(client.put(url, json=body, headers=ADMIN)) == (422, "bad_hours")
    overlapping = MORNINGS + [{"weekday": 0, "start_time": "10:00", "end_time": "12:00"}]
    assert error(client.put(url, json=overlapping, headers=ADMIN)) == (422, "bad_hours")
    assert free() == before


def test_day_list_shows_every_doctor_in_time_order_without_cancelled(client, book):
    book("14:00", phone="0712000001")
    book("10:00", phone="0712000002", doctor_id=2)
    book("10:00", phone="0712000003", day="2027-01-12")
    gone = book("11:00", phone="0712000004").json()["id"]
    client.patch(f"/appointments/{gone}/cancel", json={"reason": "Travelling"})
    day = client.get("/admin/appointments", params={"date": "2027-01-11"}, headers=ADMIN).json()
    assert [(a["starts_at"], a["doctor_id"]) for a in day] == [(at("10:00"), 2), (at("14:00"), 1)]


def miss(client, appointment_id):
    return client.patch(f"/admin/appointments/{appointment_id}/missed", headers=ADMIN)


def test_three_missed_appointments_need_a_talk_with_the_clinic(client, book, clock):
    booked = [book(t).json() for t in ("08:00", "08:30", "09:00")]
    clock.set("09:00")
    assert [miss(client, a["id"]).json()["status"] for a in booked[:2]] == ["missed", "missed"]
    last = book("11:00").json()  # two missed: flagged for the clinic, but still allowed
    day = client.get("/admin/appointments", params={"date": "2027-01-11"}, headers=ADMIN).json()
    assert [(a["id"], a["missed_before"]) for a in day] == [(booked[2]["id"], 2), (last["id"], 2)]

    assert miss(client, booked[2]["id"]).status_code == 200
    assert error(book("12:00")) == (409, "confirm_with_clinic")
    assert book("12:00", phone="0722000000").status_code == 201
    assert book("15:00", headers=ADMIN).status_code == 201  # the clinic itself can still book for them
    url = f"/admin/patients/{last['patient_id']}/allow-booking"
    assert client.post(url, headers=ADMIN).status_code == 204
    assert book("12:30").status_code == 201


def test_only_a_started_booking_can_be_marked_missed_and_only_once(client, book, clock):
    appointment_id = book("10:00").json()["id"]
    assert error(miss(client, appointment_id)) == (409, "not_started")
    clock.set("10:20")
    assert error(client.patch(f"/admin/appointments/{appointment_id}/missed")) == (401, "admin_key_required")
    assert miss(client, appointment_id).status_code == 200
    assert error(miss(client, appointment_id)) == (409, "not_booked")
    url = f"/appointments/{appointment_id}"
    assert error(client.patch(f"{url}/cancel", json={"reason": "Too late"}, headers=ADMIN)) == (
        409,
        "already_missed",
    )
    move = client.patch(f"{url}/reschedule", json={"starts_at": at("15:00")}, headers=ADMIN)
    assert error(move) == (409, "already_missed")
    missing = "00000000-0000-0000-0000-000000000000"
    assert error(miss(client, missing)) == (404, "appointment_not_found")
    assert error(client.post(f"/admin/patients/{missing}/allow-booking", headers=ADMIN)) == (
        404,
        "patient_not_found",
    )


def test_booking_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200 and "Book an appointment" in response.text


def test_clinic_endpoints_need_the_key(client):
    assert error(client.get("/admin/appointments?date=2027-01-11")) == (401, "admin_key_required")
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
    phone = {"phone": "0712345678"}
    code = client.post("/login/code", json=phone).json()["demo_code"]
    session = client.post("/login/verify", json=phone | {"code": code}).json()
    assert (session["phone"], session["patient_id"]) == ("+254712345678", None)
    booked = book(headers={"Authorization": f"Bearer {session['token']}"})
    assert booked.status_code == 201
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
