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

- **Patients who keep missing appointments can still book, but they have to answer for it.** They are flagged, and after 3 missed appointments they must contact the clinic and confirm they will come. Claude Code asked me the question; the answer is mine. Patients should carry some accountability and responsibility too, not only the clinic.
- **Nothing counts as done until the person who asked for it confirms by email.** I test twice, in the test system and in live, and then ask them to check it. This is how I already work when I put systems into organisations. It is a required step in the [go-live plan](docs/GO_LIVE.md).
