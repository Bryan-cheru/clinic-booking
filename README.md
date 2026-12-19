# Clinic booking API

Patients see which 30-minute slots a doctor has free, book one, move it or cancel it. Built with FastAPI and PostgreSQL.

**Status:** the API is complete and tested. The pipeline and the live deployment described in section 3 are being added next.

[Design](#1-system-design) · [API](#2-api) · [Deployment](#3-deployment-and-cicd)

## 1. System design

### Models

| Model | What it holds |
|---|---|
| **Doctor** | Name and specialty |
| **WorkingHours** | Weekday, start and end for one doctor. Several rows per day are allowed, so a lunch break is a gap between two rows |
| **Patient** | Name and phone number. The phone number identifies the patient |
| **Appointment** | Doctor, patient, start time, status (`booked` or `cancelled`), cancellation reason, and whether the clinic needs to review it |
| **LoginCode, PatientSession** | One-time codes and the sessions they create |

Free slots are not stored. They are worked out from the working hours minus the booked appointments, so there is nothing to keep in sync when hours change.

### Components

- **Routes** handle HTTP only: input, output and status codes.
- **Services** hold the rules: `scheduling` for hours and slots, `booking` for appointments, `login` for one-time codes.
- **PostgreSQL** is the final guard against double booking.

### Business rules

The brief left these open. These are the decisions made for the clinic.

| Question | Decision |
|---|---|
| Can a patient cancel at any time? | Up to 2 hours before. After that only the clinic can cancel |
| Does rescheduling have a cutoff? | The same 2 hours. Otherwise a patient could move a late appointment to next week and then cancel it |
| Can a patient hold several bookings? | Yes, up to 3 upcoming (configurable), never two at the same time |
| Is a login needed to book? | No. A guest books with a name and phone number. Seeing a list of appointments needs a one-time code |
| What if a doctor's hours change? | Existing bookings stay. Those outside the new hours are flagged for the clinic to move or cancel |
| What if a family shares a phone? | Each appointment keeps the name it was booked with. The limits apply to the phone number |
| How soon can a slot be booked? | At least 1 hour ahead |

### Key decisions

**Two people booking the same slot.** Checking that a slot is free and then inserting leaves a gap where both checks pass. A booking therefore locks the doctor's row first, so bookings for one doctor happen one at a time. Behind that, a unique index on doctor and start time, covering only `booked` rows, makes a double booking impossible even if the code is wrong. Because cancelled rows are outside the index, a cancelled slot is free again at once.

**Rescheduling is one update, not a cancel and a new booking.** If the new slot is taken, nothing changes and the patient keeps the old one.

**All slots start on the hour or half hour.** Working hours must too. Two appointments then overlap only if they start at the same time, which a plain unique index can enforce.

**Time.** Times are stored in UTC. Working hours are read in the clinic's timezone, `Africa/Nairobi`. Requests must include an offset, such as `2027-01-11T09:00:00+03:00`, so a time can never be misread.

### Trade-offs

- **Locking per doctor** limits how fast one doctor can be booked. That is far above what a clinic needs, and different doctors do not affect each other.
- **Guests manage a booking with its ID**, a random UUID. It is simple and needs no account, but anyone who has the ID can cancel the appointment.
- **A fixed 30-minute slot** keeps the overlap rule simple. Variable lengths would need a PostgreSQL range exclusion constraint instead.
- **Rescheduling overwrites the old time**, so the history of moves is not kept.

### Growing

More clinics would mean a `Clinic` model that owns doctors and a timezone. The API keeps no state in memory, so more copies can run behind a load balancer. The availability query reads one doctor and one day through an index, so it stays fast as history grows.

## 2. API

| Request | What it does |
|---|---|
| `GET /doctors` | List doctors |
| `GET /doctors/{id}/availability?date=2027-01-11` | Free slots on a day |
| `POST /appointments` | Book a slot |
| `PATCH /appointments/{id}/cancel` | Cancel with a reason |
| `PATCH /appointments/{id}/reschedule` | Move to another slot |
| `GET /patients/{id}/appointments` | Upcoming appointments, soonest first. Needs a login |
| `POST /login/code`, `POST /login/verify` | Get a one-time code and swap it for a token |
| `PUT /admin/doctors/{id}/working-hours` | Clinic: change hours and see which bookings are affected |
| `GET /admin/appointments/needs-review` | Clinic: bookings waiting to be moved or cancelled |

```sh
curl -X POST "$URL/appointments" -H "Content-Type: application/json" -d '{
  "doctor_id": 1,
  "starts_at": "2027-01-11T09:00:00+03:00",
  "patient_name": "Jane Wambui",
  "patient_phone": "0712345678"
}'
```

Clinic requests send the key in an `X-Admin-Key` header. With it, staff can also cancel or move any appointment after the cutoff, and move one to another doctor.

Every error has the same shape, with a fixed `code` for programs and a `message` for people:

```json
{ "code": "slot_taken", "message": "That slot has just been taken. Please choose another." }
```

| Status | When |
|---|---|
| 401 | Login or clinic key missing or wrong |
| 404 | No such doctor or appointment |
| 409 | The request is fine but clashes with the current state: slot taken, already cancelled, past the cutoff, booking limit reached |
| 422 | The request itself is wrong: in the past, less than 1 hour ahead, outside working hours, not a half-hour slot, missing field |

### Run locally

Needs [uv](https://docs.astral.sh/uv/) and PostgreSQL.

```sh
createdb clinic_dev && createdb clinic_test
cp .env.example .env
uv sync
uv run alembic upgrade head
uv run python -m app.seed          # five example doctors
uv run uvicorn app.main:app --reload
uv run pytest                      # uses clinic_test
```

### Tests

They run against real PostgreSQL, because the double-booking guard lives in the database. `tests/test_concurrency.py` sends simultaneous requests for the same slot and checks that exactly one wins. It also switches off the application's own checks to show that the database still refuses a double booking.

### Not built

- **SMS.** No provider is connected, so the live demo returns login codes in the response (`DEMO_MODE`). Anyone can therefore log in as any number: use made-up patients only. With demo mode off, login is refused until a provider is added.
- **Phone verification before booking.** A guest's number is only verified when they log in, so someone could book with another person's number.
- **Notifying patients.** The clinic sees which bookings an hours change affects, but has to contact the patients itself.
- **Staff accounts.** One shared key stands in for them, so the system cannot tell which staff member made a change.

## 3. Deployment and CI/CD

- **Where:** Railway, as a Docker container with a managed PostgreSQL database.
- **Pipeline:** GitHub Actions runs on every pull request. It checks style, runs all tests against PostgreSQL 16, and confirms that the models match the migrations.
- **Deploy trigger:** merging a pull request into `main`. The same checks run on `main`, and Railway deploys only after they pass.
- **On start:** the container applies migrations, adds the example doctors if there are none, and starts the API. Railway sends traffic to the new version only once `/health` answers, which includes a database query.
