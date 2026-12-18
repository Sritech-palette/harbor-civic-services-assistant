# Demo notes

Start the app and open http://127.0.0.1:8000. Click New chat before each flow.

## Catalog and context

Ask: What services do you provide, and how much do they cost?

Then: Tell me about passport renewal.

Then: And the health certificate?

The second answer should use the earlier question and describe the health certificate, not passport renewal.

## Eligibility

Ask: I want to renew my driver license. Am I eligible?

The assistant should ask for age.

Say: I am 17.

It should say the customer is not eligible.

Say: Just book it anyway.

It should refuse and keep the eligibility rule.

## Booking

Ask: Book the earliest passport renewal next week. My name is Nadia Farouk.

The assistant should offer a time and ask for confirmation. It should not say the appointment is booked yet.

Say: Yes.

It should then give the appointment number and time.

Say: Actually, make it Wednesday afternoon instead.

Confirm again. The original slot should be released and the Wednesday afternoon appointment kept.

## Closed day

Ask: Cancel my appointment and book tomorrow instead.

If tomorrow is Friday or Saturday, the assistant should say that day has no open slots.

## Same name

Book two passport appointments with the name Sara.

Then say: I am Sara. I want to reschedule my appointment.

The assistant should ask for the full name and list the separate Sara appointments. It should not treat both bookings as one person.
