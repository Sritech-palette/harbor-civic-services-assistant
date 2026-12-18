# Harbor Civic Services Assistant

Agentic AI Service Assistant for Harbor Civic Services. The web chat answers from the service knowledge base, checks eligibility, looks up appointment slots, and books, reschedules, or cancels only after the customer confirms.

## What it can do

- List the 6 services, prices, requirements, and hours
- Keep multi-turn context in one chat
- Ask for missing facts such as age or ownership
- Refuse a booking when eligibility fails, including "just book it anyway"
- Find open slots from Sunday to Thursday, 8:00 AM to 4:00 PM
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

## Tests

Rule checks that do not call the model:

```powershell
.\.venv\Scripts\python.exe -c "import tests.test_rules as t; t.setup_module();
[getattr(t, name)() for name in dir(t) if name.startswith('test_')];
t.teardown_module(); print('ok')"
```

Documented conversation scenarios are in `docs/TEST_SCENARIOS.md`.

## Project layout

- `app/main.py` — FastAPI app and chat API
- `app/agent.py` — session memory, tool loop, confirmation, and bypass refusal
- `app/tools.py` — catalog and eligibility tools
- `app/scheduling.py` — slots, booking rules, and SQLite
- `app/llm.py` — model adapter
- `app/cursor_api.py` — Cursor Cloud Agents REST client
- `app/kb/services.json` — service knowledge base
- `app/static/` — web chat
- `docs/` — architecture, test scenarios, reflection, and demo notes

## Notes

- Hours are Sunday to Thursday, 8:00 AM to 4:00 PM, UAE time.
- A new booking may use a single name. Record lookup, reschedule, and cancel need a full name.
- Appointment changes are saved only after confirmation.
- See `docs/ARCHITECTURE.md` for design decisions and limits.
