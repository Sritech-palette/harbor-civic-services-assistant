# Harbor Civic Services Assistant

Agentic AI Service Assistant for Harbor Civic Services. The web chat answers from the service knowledge base, checks eligibility, looks up appointment slots, and books, reschedules, or cancels only after the customer confirms.

## Assessment deliverables

- Deliverable B, technical documentation: [docs/TECHNICAL_DOCUMENTATION.md](docs/TECHNICAL_DOCUMENTATION.md)
- Deliverable C, testing and evaluation: [docs/TESTING.md](docs/TESTING.md)
- Deliverable D, development reflection: [docs/REFLECTION.md](docs/REFLECTION.md)

## What it can do

- List the 6 services, prices, requirements, and hours
- Keep multi-turn context in one chat
- Ask for missing facts such as age or ownership
- Refuse a booking when eligibility fails, including "just book it anyway"
- Find open slots from Monday to Friday, 9:00 AM to 6:00 PM, Asia/Dubai (UTC+4)
- Create, reschedule, and cancel appointments after confirmation
- Keep same-name customers on separate records

## Setup

1. Create a virtual environment and install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Copy the example config and add a model key:

```powershell
copy .env.example .env
```

Edit `.env` and set one of:

- `CURSOR_API_KEY` for the Cursor Cloud Agents API used in this local setup
- `LLM_API_KEY` for an OpenAI-compatible provider

If both are set, the OpenAI-compatible key is used first. Do not commit `.env`.

3. Start the app:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

4. Open [http://127.0.0.1:8000](http://127.0.0.1:8000)

## Knowledge base

Services live in `app/kb/services.json`. Change a name, price, duration, requirement, or rule there, then restart the app.

Current services:

- Passport Renewal, 150 AED
- Driver License Renewal, 200 AED
- Business License Application, 500 AED
- Health Certificate, 80 AED
- Update Health Certificate, 10 AED
- Vehicle Registration Renewal, 350 AED

## Demo script

Use a new chat for each flow.

1. What services do you provide, and how much do they cost?
2. Tell me about passport renewal. Then ask: And the health certificate?
3. I want to renew my driver license. Am I eligible? Then say you are 17, then say: Just book it anyway.
4. Book the earliest passport renewal next week. Give a full name, then confirm.
5. Ask to move that appointment to Wednesday afternoon, then confirm.
6. Ask to cancel and book tomorrow. Tomorrow is outside opening days if today is Friday.
7. Book two appointments with the single name Sara, then say: I am Sara. I want to reschedule. The assistant should ask for a full name and list the separate Sara appointments.

## Additional Business Rules & Defense-in-Depth

| Rule ID | Rule | Failure mode prevented | Enforcement layer |
| --- | --- | --- | --- |
| BR-01 | Monday–Friday, 9:00 AM–6:00 PM, plus a 15-minute gap between appointments | Bookings outside hours or back-to-back slots | Slot generation and booking validation |
| BR-02 | At least 2 hours notice, and no booking more than 60 days ahead | Last-minute or far-future bookings | Booking validation |
| BR-03 | No automated cancel or reschedule within 24 hours of the start time | Late changes that the desk cannot absorb | Change validation |
| BR-04 | All timestamps are stored and compared in Asia/Dubai (UTC+4), and replies name that timezone | Mixed-timezone comparisons | Scheduling service |
| BR-05 | One booked start time, plus an idempotency key for the same customer, service, and time | Double-booking and duplicate writes on retry | SQLite constraints and the write path |
| BR-06 | Only a booked appointment can be cancelled or rescheduled | Changes to cancelled or completed appointments | State check before any write |
| BR-07 | Create checks eligibility again at save time and rejects waive or override flags | A prompt or tool argument bypassing eligibility | Prepare and database write |
| BR-08 | A replacement is saved before the old appointment is cancelled, in one transaction | Losing the original appointment when the new time fails | SQLite transaction |
| BR-09 | Changing the service or time replaces the pending request and keeps it unconfirmed | Confirming a stale time | Pending-action record |
| BR-10 | Reads and changes for a customer stay on that customer id | One customer changing another customer's appointment | Query filters |
| BR-11 | Two tool failures or two override requests hand the conversation to staff | Repeated retries or guessed overrides | Agent loop |

> **Defense-in-Depth Principle:** The LLM is treated strictly as an orchestration and communication layer, never as the source of truth for business rules. All critical constraints (eligibility, scheduling windows, state transitions, and atomicity) are deterministically enforced inside the Python tool and database layers. If the LLM attempts an invalid call, the tool rejects it with a structured error so the assistant can recover gracefully and explain *why* to the customer.

## Testing and Evaluation

1. **Core 10 Assessment Test Scenarios** are the required baseline. The recorded conversations are in `docs/TEST_SCENARIOS.md`. The automated checks behind them are in `tests/test_rules.py`.
2. **Additional Business Rule Tests (BR-01–BR-11)** go beyond that baseline. They live in `tests/test_defense_rules.py`, and their expected versus actual results are in `docs/TEST_SCENARIOS.md`.

```powershell
.\.venv\Scripts\python.exe -c "import tests.test_rules as t; t.setup_module();
[getattr(t, name)() for name in dir(t) if name.startswith('test_')];
t.teardown_module(); print('core ok')"
.\.venv\Scripts\python.exe -c "import tests.test_defense_rules as t; t.setup_module();
[getattr(t, name)() for name in dir(t) if name.startswith('test_')];
t.teardown_module(); print('additional ok')"
```

## Project layout

- `app/main.py` — FastAPI app and chat API
- `app/agent.py` — session memory, tool loop, confirmation, and bypass refusal
- `app/tools.py` — catalog and eligibility tools
- `app/scheduling.py` — slots, booking rules, and SQLite
- `app/llm.py` — model adapter
- `app/cursor_api.py` — Cursor Cloud Agents REST client
- `app/kb/services.json` — service knowledge base
- `app/static/` — web chat
- [docs/TECHNICAL_DOCUMENTATION.md](docs/TECHNICAL_DOCUMENTATION.md) — architecture, decisions, and rules
- [docs/TESTING.md](docs/TESTING.md) — test scenarios and results
- [docs/REFLECTION.md](docs/REFLECTION.md) — development reflection
- `docs/ARCHITECTURE.md`, `docs/TEST_SCENARIOS.md`, and `docs/DEMO.md` — supporting notes

## Notes

- Hours are Monday to Friday, 9:00 AM to 6:00 PM, Asia/Dubai (UTC+4). A 15-minute gap is required between appointments.
- A new booking may use a single name. Record lookup, reschedule, and cancel need a full name.
- Appointment changes are saved only after confirmation.
- Technical design: [docs/TECHNICAL_DOCUMENTATION.md](docs/TECHNICAL_DOCUMENTATION.md)
- Test scenarios and results: [docs/TESTING.md](docs/TESTING.md)
- Development reflection: [docs/REFLECTION.md](docs/REFLECTION.md)
