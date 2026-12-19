"""Real simultaneous requests against real PostgreSQL."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import sleep

import pytest

from app.services import booking
from tests.conftest import ADMIN, at

PEOPLE = 8


def at_once(calls):
    barrier = Barrier(len(calls))

    def run(call):
        barrier.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def statuses(responses):
    return Counter(r.status_code for r in responses)


def test_one_slot_goes_to_one_patient(book):
    results = at_once([lambda i=i: book("10:00", phone=f"071200000{i}") for i in range(PEOPLE)])
    assert statuses(results) == {201: 1, 409: PEOPLE - 1}


def test_database_still_prevents_double_booking_if_the_checks_are_bypassed(book, monkeypatch):
    monkeypatch.setattr(booking, "lock_doctors", lambda *_: None)
    monkeypatch.setattr(booking, "check_slot_free", lambda *_: None)
    results = at_once([lambda i=i: book("10:00", phone=f"071200000{i}") for i in range(PEOPLE)])
    assert statuses(results) == {201: 1, 409: PEOPLE - 1}
    assert {r.json()["code"] for r in results if r.status_code == 409} == {"slot_taken"}


def test_one_patient_cannot_pass_the_limit_with_parallel_requests(book, monkeypatch):
    book("09:00")
    book("09:30")
    commit = booking.commit

    def slow_commit(db):
        sleep(0.2)  # hold the gap between counting and saving open
        commit(db)

    monkeypatch.setattr(booking, "commit", slow_commit)
    results = at_once([lambda: book("10:00", doctor_id=1), lambda: book("10:30", doctor_id=2)])
    assert statuses(results) == {201: 1, 409: 1}


@pytest.mark.parametrize("action", ["book", "reschedule"])
def test_hours_changed_during_a_booking_still_flag_it(client, book, monkeypatch, action):
    # 08:30 still fits the new hours, so only the move to 10:00 can cause a flag.
    existing = book("08:30").json()["id"] if action == "reschedule" else None
    checked, check = Event(), booking.check_slot

    def slow_check(*args):
        check(*args)
        checked.set()
        sleep(0.2)

    monkeypatch.setattr(booking, "check_slot", slow_check)

    def take_ten_oclock():
        if action == "book":
            return book("10:00")
        return client.patch(
            f"/appointments/{existing}/reschedule", json={"starts_at": at("10:00")}, headers=ADMIN
        )

    def close_at_nine():
        assert checked.wait(5)
        hours = [{"weekday": 0, "start_time": "08:00", "end_time": "09:00"}]
        return client.put("/admin/doctors/1/working-hours", json=hours, headers=ADMIN)

    booked, changed = at_once([take_ten_oclock, close_at_nine])
    assert booked.status_code in (200, 201)
    assert [a["id"] for a in changed.json()["needs_review"]] == [booked.json()["id"]]


@pytest.mark.parametrize("second_doctor", [1, 2])
def test_two_patients_swapping_slots_do_not_deadlock(client, book, second_doctor):
    a = book("10:00", phone="0712000001").json()["id"]
    b = book("11:00", phone="0712000002", doctor_id=second_doctor).json()["id"]

    def move(appointment_id, clock, doctor_id):
        body = {"starts_at": at(clock), "doctor_id": doctor_id}
        return client.patch(f"/appointments/{appointment_id}/reschedule", json=body, headers=ADMIN)

    results = at_once([lambda: move(a, "11:00", second_doctor), lambda: move(b, "10:00", 1)])
    assert statuses(results) == {409: 2}  # each slot is still held when the other asks for it


def test_cancelling_twice_at_once_succeeds_once(client, book):
    url = f"/appointments/{book().json()['id']}/cancel"
    results = at_once([lambda: client.patch(url, json={"reason": "Travelling"}) for _ in range(4)])
    assert statuses(results) == {200: 1, 409: 3}
