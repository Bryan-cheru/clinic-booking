# AI reflection

**1. What did you use AI for across the four sections?**

Most of the typing. I used Claude Code for the whole project.

- **Design:** Another AI tool drafted my first version of four clinic rules: cancelling, number of bookings, booking without an account, and changed hours. I later answered the same four questions myself and had the system rebuilt around my answers. Claude Code proposed the models, the locking and the index, and wrote the design up.
- **API, tests and booking page:** Claude Code wrote the code and the tests.
- **Doctor portraits:** Gemini generated the photos on the booking page. The doctors are made up, and the page says the portraits are AI-generated.
- **Deployment:** Claude Code wrote the Dockerfile and the pipeline.
- **Go-live plan:** Claude Code wrote it from my answers about systems I have put in. The three lessons are mine. Parts of the schedule, such as starting with one doctor, are its suggestions.

**2. One example where an AI suggestion improved the work**

Claude Code pointed out that the cancellation cutoff also has to apply to rescheduling. Otherwise a patient could move a late appointment to next week and then cancel it freely. I kept this when I changed the cutoff from 2 hours to 3.

Prompt: the four drafted rules, starting with "Patients can cancel up to 2 hours before their appointment. Cancellations within 2 hours require administrator approval."

**3. One example where AI output was wrong or incomplete, and how it was caught**

The first tests for simultaneous requests were too weak. If a doctor's hours change while a patient is moving an appointment, a lock makes sure the moved appointment is still checked against the new hours. All the tests passed, but they still passed with that lock removed.

This came out when Claude Code removed the safeguards one at a time in a copy of the project and ran the tests again. Its first fix missed the problem too, because the appointment in the test was flagged for a different reason. The test now uses an appointment whose old time still fits the new hours, and it fails without the lock.

**4. Two decisions made without AI, and why I trusted my own judgment**

Sometimes Claude Code asked the question. The answers below are mine, and so are the reasons. Claude Code turned them into this text. My answers as I first typed them are in [docs/MY_ANSWERS.md](docs/MY_ANSWERS.md).

- **Cancelling: free until 3 hours before, then a supervisor decides.** The AI draft said 2 hours, with an administrator able to override at any time. I threw that draft out and wrote my own answer: 3 hours gives the clinic time to give the slot to another patient. A later cancellation is put on hold, and the patient stays booked until a supervisor approves it. I trusted myself here because this is a rule about how the clinic runs, not a technical choice. Rules like this belong to the people who run the place, and agreeing them with the person in charge is the first step of my [go-live plan](docs/GO_LIVE.md).
- **Nothing counts as done until the person who asked for it confirms by email.** I test twice, in the test system and in live, and then ask them to check it. This is how I already work when I put systems into organisations. Users often report a "broken" system when the real gap is training, so the only proof that something works is the user saying so. It is a required step in the go-live plan.

Other rules I decided myself, with my reasons:

- **Patients who keep missing appointments can still book, but they have to answer for it.** They are flagged, and after 3 missed appointments they must contact the clinic and confirm they will come. Patients should carry some accountability and responsibility too, not only the clinic.
- **Patients who have not confirmed a change are called.** If a doctor's hours change, a supervisor sends a notice, the patient confirms, and anyone who has not confirmed is called. Otherwise a patient who never saw the notice comes to the hospital for nothing.
- **No limit on bookings, but never two at the same time.** The AI draft capped it at 3 upcoming appointments. I removed the cap and kept the rule against overlaps.
- **Verify the phone number before booking.** This stops spam bookings, so the slots go to real patients. A fake number cannot get a code, so it cannot book.
