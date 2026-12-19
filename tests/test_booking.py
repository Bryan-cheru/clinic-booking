import pytest

from tests.conftest import ADMIN, at, verified


def error(response):
    return response.status_code, response.json()["code"]


def test_availability_follows_hours_breaks_and_notice(client, clock, free):
    assert free()[0] == "08:00" and free()[-1] == "16:30"
    assert "12:30" in free() and "13:00" not in free() and "13:30" not in free()
    assert len(free()) == 16
    clock.set("09:15")
    assert free()[0] == "10:30"  # 10:00 is less than an hour away
    assert free(day="2027-01-16") == []  # Saturday
    assert free(day="2027-01-08") == []  # last week


def test_availability_errors(client):
    assert error(client.get("/doctors/99/availability", params={"date": "2027-01-11"})) == (
        404,
        "doctor_not_found",
    )
    assert error(client.get("/doctors/1/availability", params={"date": "soon"})) == (422, "invalid_request")
    assert error(client.get("/doctors/1/availability")) == (422, "invalid_request")


def test_booking_takes_the_slot_for_that_doctor_only(book, free):
    response = book("10:00")
    assert response.status_code == 201
    body = response.json()
    assert (body["status"], body["starts_at"], body["ends_at"]) == ("booked", at("10:00"), at("10:30"))
    assert "10:00" not in free(1)
    assert "10:00" in free(2)
    assert error(book("10:00", phone="0722000000")) == (409, "slot_taken")


@pytest.mark.parametrize(
    ("clock_time", "code"),
    [
        ("06:30", "in_the_past"),
        ("07:00", "in_the_past"),
        ("07:30", "too_soon"),
        ("10:15", "not_a_slot"),
        ("13:00", "outside_working_hours"),
        ("17:00", "outside_working_hours"),
        ("23:30", "outside_working_hours"),
    ],
)
def test_bad_times_are_refused(book, clock_time, code):
    assert error(book(clock_time)) == (422, code)


def test_one_hour_notice_is_exact(book, clock):
    assert book("08:00").status_code == 201  # it is exactly 07:00
    clock.set("07:31")
    assert error(book("08:30", phone="0722000000")) == (422, "too_soon")


def test_same_moment_in_another_offset_is_the_same_slot(client, book):
    assert book("10:00").status_code == 201
    body = {"doctor_id": 1, "patient_name": "Ali Noor", "patient_phone": "0722000000"}
    headers = verified("0722000000")
    utc = client.post("/appointments", json=body | {"starts_at": "2027-01-11T07:00:00Z"}, headers=headers)
    assert error(utc) == (409, "slot_taken")
    assert error(client.post("/appointments", json=body | {"starts_at": "2027-01-11T11:00:00"})) == (
        422,
        "invalid_request",
    )


def test_bad_input_gets_a_clear_message_without_repeating_it(client):
    response = client.post(
        "/appointments", json={"doctor_id": 1, "starts_at": at("10:00"), "patient_phone": "12"}
    )
    assert error(response) == (422, "invalid_request")
    assert "patient_name" in response.json()["message"] and "Kenyan number" in response.json()["message"]
    assert "input" not in response.text


def test_unknown_doctor(book):
    assert error(book(doctor_id=99)) == (404, "doctor_not_found")


def test_cancel_frees_the_slot_and_cannot_be_repeated(client, book, free):
    appointment_id = book("10:00").json()["id"]
    url = f"/appointments/{appointment_id}/cancel"
    response = client.patch(url, json={"reason": " Travelling "})
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["cancel_reason"]) == ("cancelled", "Travelling")
    assert "10:00" in free()
    assert error(client.patch(url, json={"reason": "Again"})) == (409, "already_cancelled")
    assert book("10:00", phone="0722000000").status_code == 201


def test_cancel_needs_a_reason_and_a_real_appointment(client, book):
    url = f"/appointments/{book().json()['id']}/cancel"
    assert error(client.patch(url, json={})) == (422, "invalid_request")
    assert error(client.patch(url, json={"reason": "   "})) == (422, "invalid_request")
    missing = "/appointments/00000000-0000-0000-0000-000000000000"
    assert error(client.patch(f"{missing}/cancel", json={"reason": "Travelling"})) == (
        404,
        "appointment_not_found",
    )
    assert error(client.patch(f"{missing}/reschedule", json={"starts_at": at("11:00")})) == (
        404,
        "appointment_not_found",
    )


def test_reschedule_swaps_the_slots(client, book, free):
    appointment_id = book("10:00").json()["id"]
    response = client.patch(f"/appointments/{appointment_id}/reschedule", json={"starts_at": at("15:00")})
    assert response.status_code == 200
    assert (response.json()["id"], response.json()["starts_at"]) == (appointment_id, at("15:00"))
    assert "10:00" in free() and "15:00" not in free()


def test_failed_reschedule_keeps_the_old_slot(client, book, free):
    appointment_id = book("10:00").json()["id"]
    book("11:00", phone="0722000000")
    book("12:00", doctor_id=2)
    url = f"/appointments/{appointment_id}/reschedule"
    for clock_time, expected in [
        ("11:00", (409, "slot_taken")),
        ("12:00", (409, "patient_busy")),
        ("10:00", (409, "same_slot")),
        ("13:00", (422, "outside_working_hours")),
        ("06:00", (422, "in_the_past")),
        ("15:10", (422, "not_a_slot")),
    ]:
        assert error(client.patch(url, json={"starts_at": at(clock_time)})) == expected
    assert "10:00" not in free()


def test_cancelled_appointment_cannot_be_rescheduled(client, book):
    url = f"/appointments/{book().json()['id']}"
    client.patch(f"{url}/cancel", json={"reason": "Travelling"})
    assert error(client.patch(f"{url}/reschedule", json={"starts_at": at("15:00")})) == (
        409,
        "already_cancelled",
    )


def test_only_the_clinic_can_change_the_doctor(client, book, free):
    url = f"/appointments/{book('10:00').json()['id']}/reschedule"
    move = {"starts_at": at("10:00"), "doctor_id": 2}
    assert error(client.patch(url, json=move)) == (401, "clinic_only")
    response = client.patch(url, json=move, headers=ADMIN)
    assert (response.json()["doctor_id"], response.json()["doctor_name"]) == (2, "Dr. Two")
    assert "10:00" in free(1) and "10:00" not in free(2)


def test_bookings_have_no_limit_but_must_not_overlap(book):
    for clock_time in ("08:00", "08:30", "09:00", "09:30", "10:00", "10:30"):
        assert book(clock_time).status_code == 201
    assert error(book("10:00", doctor_id=2, phone="+254 712 345 678")) == (409, "patient_busy")


def test_booking_needs_a_verified_phone(client, book, free):
    assert error(book(headers={})) == (401, "verify_phone")
    assert error(book(headers=verified("0722000000"))) == (401, "verify_phone")  # someone else's number
    assert error(book(headers={"Authorization": "Bearer made-up"})) == (401, "verify_phone")
    assert "10:00" in free()  # a number nobody can verify never holds a slot
    assert book(headers=ADMIN).status_code == 201  # the clinic books for a caller


def test_patients_cancel_freely_until_three_hours_before(client, book, clock, free):
    url = f"/appointments/{book('11:00').json()['id']}/cancel"
    clock.set("08:00")
    response = client.patch(url, json={"reason": "Travelling"})
    assert (response.status_code, response.json()["status"]) == (200, "cancelled")
    assert response.json()["notice"] is None
    assert "11:00" in free()


@pytest.mark.parametrize("approve", [True, False])
def test_late_cancellation_is_on_hold_until_a_supervisor_decides(client, book, clock, free, approve):
    url = f"/appointments/{book('11:00').json()['id']}"
    clock.set("08:01")
    held = client.patch(f"{url}/cancel", json={"reason": "Travelling"})
    assert held.status_code == 202
    assert (held.json()["status"], held.json()["cancel_requested"]) == ("booked", True)
    assert "11:00" not in free()
    assert error(client.patch(f"{url}/cancel", json={"reason": "Again"})) == (409, "already_requested")

    def waiting():
        return len(client.get("/admin/appointments/cancel-requests", headers=ADMIN).json())

    decide = f"/admin{url}/cancel-request"
    assert waiting() == 1
    assert error(client.patch(decide, json={"approve": approve})) == (401, "admin_key_required")
    decided = client.patch(decide, json={"approve": approve}, headers=ADMIN).json()
    assert decided["status"] == ("cancelled" if approve else "booked")
    assert decided["cancel_reason"] == ("Travelling" if approve else None)
    assert (decided["cancel_requested"], decided["notice"]) == (False, "to_send")
    assert ("11:00" in free()) is approve and waiting() == 0
    again = client.patch(decide, json={"approve": approve}, headers=ADMIN)
    assert error(again) == (409, "already_cancelled" if approve else "no_request")


def test_late_changes_are_for_the_clinic(client, book, clock):
    url = f"/appointments/{book('11:00').json()['id']}"
    clock.set("08:01")
    move = {"starts_at": at("15:00")}
    assert error(client.patch(f"{url}/reschedule", json=move)) == (409, "past_cutoff")
    wrong = client.patch(f"{url}/reschedule", json=move, headers={"X-Admin-Key": "guess"})
    assert error(wrong) == (401, "wrong_admin_key")
    client.patch(f"{url}/cancel", json={"reason": "Travelling"})
    moved = client.patch(f"{url}/reschedule", json=move, headers=ADMIN).json()
    assert (moved["cancel_requested"], moved["cancel_reason"]) == (False, None)  # moving settles the request
    clock.set("15:05")
    assert error(client.patch(f"{url}/cancel", json={"reason": "Forgot"})) == (409, "already_started")
    assert client.patch(f"{url}/cancel", json={"reason": "Doctor ill"}, headers=ADMIN).status_code == 200


def test_patient_is_told_when_the_clinic_cancels(client, book):
    url = f"/appointments/{book().json()['id']}/cancel"
    cancelled = client.patch(url, json={"reason": "Doctor ill"}, headers=ADMIN).json()
    assert (cancelled["status"], cancelled["notice"]) == ("cancelled", "to_send")
