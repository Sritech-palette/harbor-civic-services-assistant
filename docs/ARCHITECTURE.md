# Architecture

Harbor Civic Services Assistant is a small agentic service desk. A customer chats in the browser. The model decides whether to ask a question, answer, refuse, or call a tool. Python tools own the catalog, eligibility rules, appointment slots, and saved bookings.

## Components

```mermaid
flowchart LR
  WebUI[Web chat] --> API[FastAPI]
  API --> Agent[Agent loop]
  Agent --> LLM[Model adapter]
  Agent --> Tools[Tools]
  Tools --> KB[Knowledge base]
  Tools --> Booking[Appointment service]
  Booking --> Rules[Business rules]
  Booking --> DB[(SQLite)]
  Agent --> Memory[Session memory]
```

- `app/static/` is the chat page. It sends each message to `/api/chat` and keeps a session id in the browser.
- `app/main.py` serves the page, health, catalog, chat, and reset endpoints. It opens the appointment database at startup.
- `app/agent.py` keeps the last 20 messages, runs the tool loop, confirms short yes/no replies in code, and refuses eligibility bypass phrases after a failed check.
- `app/llm.py` and `app/cursor_api.py` call the configured model. This local setup uses the Cursor Cloud Agents API. An OpenAI-compatible key can be used instead.
- `app/tools.py` exposes catalog, eligibility, slot, and appointment tools. A tool failure returns an error and does not claim a saved change.
- `app/kb/services.json` is the service knowledge base.
- `app/scheduling.py` checks slots and enforces booking rules before any write. SQLite stores customers, appointments, and one pending confirmation per session.

## Agent behavior

Each turn, the model must return one JSON action:

- `tool` to look something up or prepare a change
- `ask` when a required fact is missing
- `reply` when the tool result is enough to answer
- `refuse` when a rule blocks the request

The loop allows up to 6 tool calls in one turn. After a tool result, the model is told to ask for missing information, refuse an ineligible request, and treat `confirmation_required` as unsaved.

Short replies such as "Yes" or "No" are handled in Python when a confirmation is pending. The model cannot mark a booking as saved. A booking, reschedule, or cancel is reported as done only when the tool result has `saved: true`.

## Business rules

These checks live in Python:

- Appointments cannot start in the past, need 2 hours notice, and cannot be more than 60 days ahead.
- The desk is open Monday to Friday, 9:00 AM to 6:00 PM, Asia/Dubai (UTC+4), with a 15-minute gap between appointments.
- Cancel and reschedule are blocked within 24 hours of the start time.
- Only a booked appointment can change. Cancelled and completed appointments stay closed.
- A replacement is written before the old appointment is cancelled, inside one database transaction.
- Eligibility is checked again when the booking is saved. Waive and override flags are rejected.
- One counter is open, so a booked slot cannot be given to another customer.
- The same customer cannot hold two overlapping appointments.
- Eligibility is checked before a booking is prepared. A failed check cannot be waived.
- Create, reschedule, and cancel wait for confirmation.
- If the same full name already has one appointment for that service, a new booking request is treated as a reschedule.

## Customer identity

A new booking may use a single name such as Sara. Each single-name booking creates a separate customer record.

Checking, rescheduling, or cancelling requires a full name. If the customer gives only Sara, the assistant asks for the full name and lists the separate appointments that start with Sara. It does not assume those records are the same person.

If the customer then gives a full name and an appointment number, only that record is changed. A record stored as Sara can be updated to the full name. Two customers with the same exact full name are not merged. The assistant asks which appointment number is theirs.

## Knowledge base

Edit `app/kb/services.json` to change a service, price, duration, requirement, or eligibility rule. Restart the app after the edit. The catalog is loaded once per process.

## Limits

- Conversation memory is in process memory. A server restart starts a new model session. Saved appointments remain in SQLite.
- The model can still choose the wrong tool. The backend still refuses an illegal booking.
- Two people with the same full name are separated by appointment number. There is no phone number or ID field yet.
- Slot search uses fixed counter hours. It does not model staff leave or public holidays beyond Saturday and Sunday.
- Cursor Cloud Agents is used here as the model backend. It is slower than a normal chat completion API.
