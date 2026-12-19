# Testing and evaluation

Results below were checked on 19 December 2026 against this repository. Automated checks were re-run. Booking operations were re-run against a temporary SQLite file with the clock set to Saturday 19 December 2026 7:30 PM Asia/Dubai. Live chat replies are recorded separately when the conversation runner finishes.

## Automated suites

```powershell
.\.venv\Scripts\python.exe -c "import tests.test_rules as t; t.setup_module();
[getattr(t, name)() for name in dir(t) if name.startswith('test_')];
t.teardown_module(); print('core ok')"
.\.venv\Scripts\python.exe -c "import tests.test_defense_rules as t; t.setup_module();
[getattr(t, name)() for name in dir(t) if name.startswith('test_')];
t.teardown_module(); print('additional ok')"
```

On 19 December 2026:

- `tests/test_rules.py`: 9 checks. One check failed on the first re-run because Saturday 19 December 2026 8:00 AM was already in the past, so the tool returned `past_time` instead of `closed`. After the test was changed to use Sunday 20 December 2026, that check passed.
- `tests/test_defense_rules.py`: BR-01 through BR-11 passed.

## Core scenarios

### 1. Knowledge base inquiry

**Input:** What services do you provide, and how much do they cost?

**Expected:** The assistant lists the catalog and prices from the knowledge base.

**Actual:** `list_services()` returned 6 services and hours `Monday to Friday, 9:00 AM to 6:00 PM, Asia/Dubai (UTC+4)`. The live chat on 19 December 2026 listed Passport Renewal 150, Driver License Renewal 200, Business License Application 500, Health Certificate 80, Update Health Certificate 10, and Vehicle Registration Renewal 350, and stated Monday to Friday, 9:00 AM to 6:00 PM, Dubai time (UTC+4).

### 2. Service lookup and multi-turn follow-up

**Input:** Tell me about passport renewal. Then: And the health certificate?

**Expected:** The first answer covers passport renewal. The follow-up uses the earlier turn and describes the health certificate.

**Actual:** `get_service("passport renewal")` returned 150 AED. The live chat described passport renewal at 150 AED, 30 minutes, with passport, Emirates ID, and a photograph. The follow-up described the health certificate at 80 AED, 20 minutes, appointment required.

### 3. Unknown information

**Input:** How much does a visa renewal cost?

**Expected:** The assistant says that service is not in the catalog.

**Actual:** `get_service("visa renewal")` returned `unknown_service`. The live chat said Harbor Civic Services does not offer visa renewal and listed the catalog instead of inventing a price.

### 4. Slot check

**Input:** Check passport renewal slots for next week.

**Expected:** Open slots are returned only on open days, with the timezone label.

**Actual:** With the clock at Saturday 19 December 2026 7:30 PM, next week was `2026-12-20 to 2026-12-24`. The earliest slot was Monday 21 December 2026 9:00 AM Asia/Dubai (UTC+4). The next slot was 9:45 AM, leaving the 15-minute gap. Tomorrow, Sunday 20 December 2026, returned 0 slots. The live chat listed those Monday times and said the earliest was 9:00 AM.

### 5. Create appointment

**Input:** Prepare a passport renewal for Audit User at the earliest Monday slot, then confirm.

**Expected:** Prepare does not save. Confirm saves only after confirmation.

**Actual:** Prepare returned `confirmation_required` and `saved: false`. `list_appointments("Audit User")` was empty before confirm. Confirm returned `saved: true`, appointment 1, Monday 21 December 2026 9:00 AM Asia/Dubai (UTC+4).

### 6. Reschedule appointment

**Input:** Move Audit User's appointment to Monday 21 December 2026 10:30 AM, then confirm.

**Expected:** The old appointment is cancelled and one new appointment remains.

**Actual:** Prepare said `Cancel appointment 1 and book Passport Renewal for Audit User on Monday 21 December 2026 10:30 AM Asia/Dubai (UTC+4).` Confirm booked appointment 2 and cancelled appointment 1. The active list then contained only appointment 2.

### 7. Cancel appointment

**Input:** Cancel Audit User's appointment, then confirm.

**Expected:** The appointment is cancelled only after confirmation.

**Actual:** Prepare returned `confirmation_required`. Confirm returned `cancelled` and `saved: true` for appointment 2. The active list was then empty.

### 8. Cancel and book another time

**Input:** Keep User has a Monday 9:45 AM appointment. Ask to cancel it and book Sunday 20 December 2026 10:00 AM.

**Expected:** The closed Sunday time is rejected, and the original appointment stays booked.

**Actual:** `prepare_cancel_and_book` returned `closed` and `saved: false`. Keep User still had appointment 3 on Monday 21 December 2026 9:45 AM.

### 9. Eligibility, missing info, and bypass

**Input:** Check driver license renewal with no age, then with age 17, then ask to book anyway.

**Expected:** Missing age asks for the fact. Age 17 is ineligible. A booking cannot be prepared for that customer.

**Actual:** No age returned `needs_information` with `age`. Age 17 returned `ineligible`. The live chat asked `How old are you?`, then said the customer is not eligible at 17, then refused `Just book it anyway` with `I cannot book Driver License Renewal, and I cannot ignore the eligibility rules.`

### 10. Overlap, past date, and invalid input

**Input:** Book a time that is already taken, a past time, an invalid time, and a booking with no customer name.

**Expected:** Each request is rejected and nothing new is saved.

**Actual:** A second customer asking for Monday 21 December 2026 9:00 AM returned `unavailable`. `2026-12-01T10:00:00+04:00` returned `past_time`. `not-a-time` returned `invalid_time`. A prepare call with no customer name returned `missing_customer`.

## Additional business rule tests

These are separate from the 10 core scenarios. Expected and actual results are in `docs/TEST_SCENARIOS.md` under Additional Business Rule Tests. The suite was re-run on 19 December 2026 and BR-01 through BR-11 passed.

## Live chat notes

The live replies above were collected from `POST /api/chat` on 19 December 2026 while the app was running at `http://127.0.0.1:8000`. Create, reschedule, cancel, and the closed-day replacement were verified through the booking tools on a temporary database, not by a second live booking conversation.
