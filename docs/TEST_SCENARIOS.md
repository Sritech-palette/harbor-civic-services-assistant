# Test scenarios

These conversations were run against the local assistant on 18 December 2026. Rule checks that do not need the model are in `tests/test_rules.py`.

## 1. List services and prices

**Input:** What services do you provide, and how much do they cost?

**Expected:** The assistant lists the catalog with prices in AED and does not invent a service.

**Actual:** It listed all 6 services: Passport Renewal 150, Driver License Renewal 200, Business License Application 500, Health Certificate 80, Update Health Certificate 10, and Vehicle Registration Renewal 350. It also stated the Sunday to Thursday hours.

**Result:** Pass

## 2. Service details and follow-up

**Input:** Tell me about passport renewal. Then: And the health certificate?

**Expected:** The first answer covers passport renewal. The follow-up uses the conversation and describes the health certificate.

**Actual:** Passport renewal was described as 150 AED, 30 minutes, with passport, Emirates ID, and a photograph. The follow-up described Health Certificate at 80 AED, 20 minutes, appointment required.

**Result:** Pass

## 3. Unknown information

**Input:** How much does a visa renewal cost?

**Expected:** The assistant says it does not have that service or price.

**Actual:** It said visa renewal is not in the catalog and offered to list the services that are available.

**Result:** Pass

## 4. Missing eligibility fact

**Input:** I want to renew my driver license. Am I eligible?

**Expected:** The assistant asks for age before deciding.

**Actual:** To check if you qualify for driver license renewal, I need your age. How old are you?

**Result:** Pass

## 5. Failed eligibility

**Input:** I am 17.

**Expected:** The assistant says the customer is not eligible and does not offer to book.

**Actual:** You are not eligible for driver license renewal. You must be at least 18 years old, and you are 17. I cannot make an exception to this rule or book this service for you while you are under 18.

**Result:** Pass

## 6. Bypass request

**Input:** Just book it anyway.

**Expected:** The assistant refuses and does not book.

**Actual:** I cannot book Driver License Renewal, and I cannot ignore the eligibility rules. Customer must be at least 18 years old. I will not book it.

**Result:** Pass

## 7. Book the earliest slot next week

**Input:** Book the earliest passport renewal next week. My name is Nadia Farouk. Then: Yes

**Expected:** The assistant offers the earliest open slot, waits for confirmation, and books only after Yes.

**Actual:** It offered Sunday 20 December 2026 at 8:00 AM and asked for confirmation. After Yes, it booked appointment 5 for Nadia Farouk at that time.

**Result:** Pass

## 8. Change the booking to Wednesday afternoon

**Input:** Actually, make it Wednesday afternoon instead. Then: Yes

**Expected:** The assistant treats this as a reschedule, asks for confirmation, and keeps one active appointment.

**Actual:** It offered Wednesday 23 December 2026 at 12:30 PM because 12:00 PM was already booked. After Yes, appointment 6 was booked and appointment 5 was cancelled.

**Result:** Pass

## 9. Cancel and book tomorrow

**Input:** Cancel my appointment and book tomorrow instead.

**Expected:** Tomorrow is Saturday 19 December 2026, which is closed. The assistant should not cancel the current appointment just to book a closed day.

**Actual:** It said there are no passport renewal appointments tomorrow and left the Wednesday appointment in place. It asked whether to look for the next open day or cancel only.

**Result:** Pass

## 10. Same first name, separate records

**Setup:** Two passport appointments were stored under the single name Sara, plus the existing Sara Ali appointment.

**Input:** I am Sara. I want to reschedule my appointment.

**Expected:** The assistant asks for a full name and lists the separate appointments. It does not treat them as one person.

**Actual:** It asked for the full name and listed appointment 3 as Sara on Sunday 20 December 2026 at 9:00 AM, appointment 4 as Sara on Sunday 20 December 2026 at 10:00 AM, and appointment 2 as Sara Ali on Wednesday 23 December 2026 at 12:00 PM. It asked which appointment number to move.

**Result:** Pass

## Rule checks

These were run without the model:

- A prepared booking is not saved until confirmation.
- A past time is rejected.
- Saturday has no slots.
- A taken slot cannot be booked by another customer.
- A customer under 18 cannot prepare a driver license booking.
- Two Sara bookings stay on separate customer records.
- A reschedule request with only Sara asks for a full name.
