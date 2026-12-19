"""Sends many people after the same slot at the same moment, then cancels the winner's booking.

The server must run in demo mode, so the script can read the codes that verify each made-up phone number.

uv run python scripts/race.py http://127.0.0.1:8000
"""

import argparse
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier

import httpx

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("url")
parser.add_argument("--people", type=int, default=20, choices=range(2, 51), metavar="2-50")
args = parser.parse_args()


def find_slot(client: httpx.Client) -> tuple[dict, str]:
    for days in range(2, 15):
        day = date.today() + timedelta(days=days)
        for doctor in client.get("/doctors").raise_for_status().json():
            found = client.get(f"/doctors/{doctor['id']}/availability", params={"date": str(day)})
            if slots := found.raise_for_status().json()["slots"]:
                return doctor, slots[-1]["starts_at"]
    raise SystemExit("No free slot in the next two weeks.")


def verify(client: httpx.Client, phone: str) -> dict[str, str]:
    sent = client.post("/login/code", json={"phone": phone})
    if not (code := sent.json().get("demo_code")):
        raise SystemExit(f"Could not get a login code: {sent.json().get('message')}")
    session = client.post("/login/verify", json={"phone": phone, "code": code}).raise_for_status().json()
    return {"Authorization": f"Bearer {session['token']}"}


limits = httpx.Limits(max_connections=args.people, max_keepalive_connections=args.people)
with httpx.Client(base_url=args.url, timeout=30, limits=limits) as client:
    doctor, starts_at = find_slot(client)
    print(f"{args.people} people want {doctor['name']} at {starts_at}")
    first = random.randrange(10**6 - args.people)
    phones = [f"+254700{first + person:06d}" for person in range(args.people)]
    headers = [verify(client, phone) for phone in phones]
    barrier = Barrier(args.people)

    def try_to_book(person: int) -> httpx.Response:
        body = {
            "doctor_id": doctor["id"],
            "starts_at": starts_at,
            "patient_name": f"Race {person}",
            "patient_phone": phones[person],
        }
        barrier.wait()
        return client.post("/appointments", json=body, headers=headers[person])

    with ThreadPoolExecutor(args.people) as pool:
        responses = list(pool.map(try_to_book, range(args.people)))

    winners = [r.json()["id"] for r in responses if r.status_code == 201]
    for outcome, count in Counter(
        "booked" if r.status_code == 201 else r.json().get("code") for r in responses
    ).items():
        print(f"{count:>3}  {outcome}")
    for appointment_id in winners:
        client.patch(
            f"/appointments/{appointment_id}/cancel", json={"reason": "Race demo"}
        ).raise_for_status()
    print("The slot is free again.")
    raise SystemExit(len(winners) != 1)
