# My answers, as I typed them

These are the answers I gave while building this, before Claude Code wrote them up. Spelling is corrected and client and vendor names are removed. The words are otherwise unchanged.

## The four clinic rules (19 December 2026)

My first version of these rules was drafted by another AI tool. Asked whether AI wrote them, I said yes. I then answered the same four questions myself, and the system was rebuilt around these answers.

| Question | AI draft (thrown out) | My answer |
|---|---|---|
| Can a patient cancel at any time? | Up to 2 hours before. Later cancellations need administrator approval, and admins can override at any time | "3 hours to the session they can cancel it. This will give time for other users/patients to be rescheduled on the slot. If they are later than 3 hours, then the booking will be on hold, and require a supervisor's approval for it to go through." |
| Can a patient hold several bookings? | Yes, but no overlaps, and a configurable maximum of 3 upcoming appointments | "The number of bookings should not be capped. Overlapping bookings are not allowed." |
| Do patients need to log in? | No. Guest booking with a verified phone number; registered patients log in with a one-time code to see their history and records | "This is to avoid spam bookings and to ensure that only real users are serviced. If the number is fake, e.g. they can't type the OTP, then they are cancelled." |
| What if a doctor's hours change? | Bookings stay, affected ones are flagged, the administrator is notified and acts, then the patient is notified | "The supervisor is responsible to alert the patients. The supervisor in this case can be anyone given the role to manage this system in the facility. So the patients receive a notification and they should confirm. If they didn't confirm, then they should be called. This will avoid patients who never got the notification from coming to the hospital." |

## Patients who keep missing appointments (19 December 2026)

Claude Code asked: should a patient who keeps missing appointments still be able to book?

> "Yes, they can book appointments, but they should be flagged in a way. Maybe after the third or fifth missed appointment they can be cooled down for some time, or first they have to contact the hospital to confirm their commitment. And if they failed, they'll be billed or fined in some way. There should be some kind of accountability and responsibility from the patient's end too."

What was built: flagging, and after 3 missed appointments (configurable) the patient must contact the clinic and confirm before booking again. Fines are left for later, because the system takes no payments.

## Putting in new systems (19 December 2026)

Claude Code asked about systems I have put into organisations. These answers shaped the [go-live plan](GO_LIVE.md).

**What went wrong in the first week?**

> "People normally think something has broken or isn't working correctly, only to find out that they hadn't been given enough training on how to operate and run the said systems. E.g. at one client, the leave approval flow broke. The HR person whom I had trained had already forgotten everything and couldn't even use the manuals, and ended up complaining that the system was not working. But in reality it was just the training."

**Who resisted using it, and what did you do?**

> "At the same client, the group HR head didn't like our system. She had been accustomed to another vendor's HR system. She said they never got any support from that vendor, but it worked for them. She has been hesitant, but all the other staff liked our system."

> "I have been in communication with her. Actually, I'm her best friend now, we talk a lot. She has started to appreciate some of the features that she never thought were there earlier."

**What do you now always check before go-live?**

> "I always test it both in the test and live environment, twice. Then I tell the HR person, or whoever reported it, to test what we just fixed or implemented, and confirm via mail that it's working as expected."
