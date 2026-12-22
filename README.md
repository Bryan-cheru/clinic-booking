# Clinic booking API

Patients see which 30-minute slots a doctor has free, book one, move it or cancel it. Built with FastAPI and PostgreSQL.

**Live:** [booking page](https://clinic-booking-production-2c87ab21.up.railway.app) · [API docs](https://clinic-booking-production-2c87ab21.up.railway.app/docs) · [health](https://clinic-booking-production-2c87ab21.up.railway.app/health). Demo mode is on, so the login code comes back in the response: use made-up patients only.

[Design](#1-system-design) · [API](#2-api) · [Deployment](#3-deployment-and-cicd) · [Go-live plan](docs/GO_LIVE.md) · [AI reflection](AI_REFLECTION.md)

## 1. System design

### Models

| Model | What it holds |
|---|---|
| **Doctor** | Name and specialty |
| **WorkingHours** | Weekday, start and end for one doctor. Several rows per day are allowed, so a lunch break is a gap between two rows |
| **Patient** | Name, phone number and missed appointments. The phone number identifies the patient |
| **Appointment** | Doctor, patient, start time, status (`booked`, `cancelled` or `missed`), cancellation reason, and three flags: the patient asked to cancel late, the clinic needs to review it, and the patient has to be told of a change |
| **LoginCode, PatientSession** | One-time codes and the sessions they create |

Free slots are not stored. They are worked out from the working hours minus the booked appointments, so there is nothing to keep in sync when hours change.

### Components

- **Routes** handle HTTP only: input, output and status codes.
- **Services** hold the rules: `scheduling` for hours and slots, `booking` for what patients do, `frontdesk` for what supervisors do, `login` for one-time codes.
- **PostgreSQL** is the final guard against double booking.

### Business rules

The brief left these open. These are the decisions made for the clinic. A supervisor is anyone the clinic gives that role. [AI_REFLECTION.md](AI_REFLECTION.md) says where AI was involved.

| Question | Decision | Why |
|---|---|---|
| Can a patient cancel at any time? | Freely until 3 hours before. After that the request is on hold until a supervisor approves it, and the patient is still booked | Other patients get time to take the slot |
| Does rescheduling have a cutoff? | The same 3 hours. After that the patient contacts the clinic | Otherwise a patient could move a late appointment to next week and then cancel it freely |
| Can a patient hold several bookings? | Yes, with no limit, but never two at the same time | Nobody can see two doctors at once |
| Is an account needed to book? | No, but the phone number must be verified with a one-time code first. Supervisors can book for people who call or walk in | It stops spam, so the slots go to real patients |
| What if a doctor's hours change? | Existing bookings stay. Those outside the new hours are flagged for a supervisor to move or cancel | The clinic decides what suits the patient, not the system |
| How does a patient learn of a change? | The supervisor sends a notice and the patient confirms it. Anyone who has not confirmed is called | A patient who never saw the notice would otherwise come for nothing |
| What if a patient keeps missing appointments? | The clinic marks them as missed and sees the count on the day's list. After 3 (configurable), the patient must contact the clinic and confirm they will come before booking again | Patients share the responsibility for keeping appointments |
| What if a family shares a phone? | Each appointment keeps the name it was booked with. The rules apply to the phone number, so a parent cannot book two children at the same time | The phone number is the only thing that is verified |
| How soon can a slot be booked? | At least 1 hour ahead | From the brief |

### Key decisions

**Two people booking the same slot.** Checking that a slot is free and then inserting leaves a gap where both checks pass. A booking therefore locks the doctor's row first, so bookings for one doctor happen one at a time. Behind that, a unique index on doctor and start time, covering only `booked` rows, makes a double booking impossible even if the code is wrong. Because cancelled rows are outside the index, a cancelled slot is free again at once.

**Rescheduling is one update, not a cancel and a new booking.** If the new slot is taken, nothing changes and the patient keeps the old one.

**Verify first, then book.** The alternative is to accept the booking and cancel it if the code never comes. A made-up number would then still block a slot for a while, which is the problem the code is there to prevent.

**All slots start on the hour or half hour.** Working hours must too. Two appointments then overlap only if they start at the same time, which a plain unique index can enforce.

**Time.** Times are stored in UTC. Working hours are read in the clinic's timezone, `Africa/Nairobi`. Requests must include an offset, such as `2027-01-11T09:00:00+03:00`, so a time can never be misread.

### Trade-offs

- **Locking per doctor** limits how fast one doctor can be booked. That is far above what a clinic needs, and different doctors do not affect each other.
- **After booking, a patient manages the appointment with its ID**, a random UUID. It is simple and needs no account, but anyone who has the ID can cancel the appointment.
- **An undecided late cancellation stays booked.** If no supervisor answers in time, the appointment stands.
- **A fixed 30-minute slot** keeps the overlap rule simple. Variable lengths would need a PostgreSQL range exclusion constraint instead.
- **Rescheduling overwrites the old time**, so the history of moves is not kept.

### Growing

More clinics would mean a `Clinic` model that owns doctors and a timezone. The API keeps no state in memory, so more copies can run behind a load balancer. The availability query reads one doctor and one day through an index, so it stays fast as history grows.

## 2. API

A small booking page is at `/`, and interactive API docs are at `/docs`.

| Request | What it does |
|---|---|
| `GET /doctors` | List doctors |
| `GET /doctors/{id}/availability?date=2027-01-11` | Free slots on a day |
| `POST /login/code`, `POST /login/verify` | Get a one-time code and swap it for a token |
| `POST /appointments` | Book a slot. Needs a token for that phone number |
| `PATCH /appointments/{id}/cancel` | Cancel with a reason. Late requests answer 202 and wait for a supervisor |
| `PATCH /appointments/{id}/reschedule` | Move to another slot |
| `PATCH /appointments/{id}/confirm-notice` | The patient knows about a change. After a call, a supervisor can record it here too |
| `GET /patients/{id}/appointments` | Upcoming appointments, soonest first. Needs a token |
| `GET /admin/appointments/cancel-requests` | Supervisor: late cancellations waiting for a decision |
| `PATCH /admin/appointments/{id}/cancel-request` | Supervisor: approve or decline one |
| `GET /admin/appointments/notices` | Supervisor: patients to tell (`to_send`) or to call (`sent`), with their phone numbers |
| `PATCH /admin/appointments/{id}/notice-sent` | Supervisor: the patient has been sent the notice |
| `PUT /admin/doctors/{id}/working-hours` | Supervisor: change hours and see which bookings are affected |
| `GET /admin/appointments?date=2027-01-11` | Supervisor: the day's bookings for all doctors |
| `PATCH /admin/appointments/{id}/missed` | Supervisor: the patient did not come |
| `POST /admin/patients/{id}/allow-booking` | Supervisor: let a patient book again after they confirm |
| `GET /admin/appointments/needs-review` | Supervisor: bookings waiting to be moved or cancelled |

To book, verify the phone number first. In demo mode the first response includes the code.

```sh
URL=https://clinic-booking-production-2c87ab21.up.railway.app
curl -X POST "$URL/login/code" -H "Content-Type: application/json" -d '{"phone": "0712345678"}'
curl -X POST "$URL/login/verify" -H "Content-Type: application/json" -d '{"phone": "0712345678", "code": "123456"}'

curl -X POST "$URL/appointments" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{
  "doctor_id": 1,
  "starts_at": "2027-01-11T09:00:00+03:00",
  "patient_name": "Jane Wambui",
  "patient_phone": "0712345678"
}'
```

Supervisor requests send the clinic's key in an `X-Admin-Key` header. With it, they can also book without a code, cancel or move any appointment after the cutoff, and move one to another doctor.

Every error has the same shape, with a fixed `code` for programs and a `message` for people:

```json
{ "code": "slot_taken", "message": "That slot has just been taken. Please choose another." }
```

| Status | When |
|---|---|
| 202 | Late cancellation received, waiting for a supervisor |
| 401 | Phone number not verified, or clinic key missing or wrong |
| 404 | No such doctor or appointment |
| 409 | The request is fine but clashes with the current state: slot taken, already cancelled, too late to move, two bookings at the same time, too many missed |
| 429 | Too many codes requested for one phone number |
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

To see it for yourself, send 20 people after one slot on a running server. One gets it, and the script then cancels that booking:

```sh
uv run python scripts/race.py http://127.0.0.1:8000
```

### Not built

- **SMS.** No provider is connected, so the live demo returns login codes in the response (`DEMO_MODE`). Anyone can therefore verify any number: use made-up patients only. With demo mode off, codes are refused until a provider is added.
- **Sending the notices.** The system tracks who has to be told, who was told and who confirmed. Until SMS is connected, the supervisor sends the message. The booking page does not show notices either.
- **Charging for missed appointments.** A fee is a possible next step if a patient still misses appointments after confirming. It needs the clinic's policy and a payment method first.
- **Staff accounts.** One shared key stands in for them, so the system cannot tell which supervisor made a change.

## 3. Deployment and CI/CD

- **Where:** Railway, as a Docker container with a managed PostgreSQL database.
- **Pipeline:** CircleCI runs on every push, so on every pull request ([.circleci/config.yml](.circleci/config.yml)). It checks style, runs all tests against PostgreSQL 16, and confirms that the models match the migrations.
- **Deploy trigger:** merging a pull request into `main`. The same checks run on `main`, and only if they pass does CircleCI deploy to Railway. The deploy step fails if the new version does not start.
- **On start:** the container applies migrations, adds the example doctors if there are none, and starts the API. Railway sends traffic to the new version only once `/health` answers, which includes a database query.
