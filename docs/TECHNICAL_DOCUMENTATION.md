# Technical documentation

Harbor Civic Services Assistant is a Python web chat that answers from a service knowledge base, checks eligibility, and books appointments only after the customer confirms. The model chooses the next step. Python tools and SQLite decide whether a booking is allowed.

## 1. Solution architecture and component flow

```mermaid
flowchart LR
  Browser[app/static] --> API[app/main.py]
  API --> Agent[app/agent.py]
  Agent --> LLM[app/llm.py]
  LLM --> Cursor[app/cursor_api.py]
  Agent --> Tools[app/tools.py]
  Tools --> KB[app/kb.py and app/kb/services.json]
  Tools --> Booking[app/scheduling.py]
  Booking --> DB[(app/data/harbor.sqlite)]
```

Request flow:

1. `app/static/app.js` posts the message and session id to `POST /api/chat` in `app/main.py`.
2. `app/main.py` calls `reply()` in `app/agent.py`.
3. `reply()` first handles a pending Yes/No in Python. Otherwise it asks the model for one JSON action.
4. If the action is `tool`, `run_tool()` in `app/tools.py` runs the named tool.
5. Catalog and eligibility tools read `app/kb/services.json` through `app/kb.py`.
6. Slot and appointment tools call `app/scheduling.py`, which validates the request and reads or writes `app/data/harbor.sqlite`.
7. The tool result goes back to the model. The customer sees only the final plain-text reply.

Files:

- `app/main.py` — FastAPI routes `/`, `/api/health`, `/api/services`, `/api/chat`, `/api/reset`. Opens the database at startup.
- `app/agent.py` — session memory, tool loop, confirmation, bypass refusal, and staff escalation.
- `app/llm.py` — chooses Cursor or an OpenAI-compatible provider.
- `app/cursor_api.py` — Cursor Cloud Agents REST client.
- `app/tools.py` — `list_services`, `get_service`, `check_eligibility`, and the booking tool names.
- `app/scheduling.py` — slots, confirmation, SQLite, and booking rules.
- `app/config.py` — paths and keys from `.env`.
- `app/kb/services.json` — the 6 services, prices, durations, and eligibility rules.

## 2. Key technical decisions

- A small custom tool loop is used instead of a larger agent framework, so each decision can be explained from `app/agent.py`.
- The catalog is not stuffed into the prompt. The model must call `list_services` or `get_service`.
- Booking writes are split into prepare and confirm. `prepare_create`, `prepare_reschedule`, `prepare_cancel`, and `prepare_cancel_and_book` return `confirmation_required` and `saved: false`.
- Short Yes replies are confirmed in `app/agent.py`, not by the model. Success is reported only when the tool result has `saved: true`.
- SQLite is used because the assessment needs saved appointments without a separate database server.
- This local setup calls the Cursor Cloud Agents REST API from `app/cursor_api.py`. The official Python SDK did not run cleanly on this Windows machine. An OpenAI-compatible key can be used instead when `LLM_API_KEY` is set.
- Timestamps use a fixed UTC+4 offset labeled `Asia/Dubai (UTC+4)`, because `ZoneInfo("Asia/Dubai")` needs `tzdata`, which is not installed here.

## 3. When the assistant responds, asks, or calls a tool

`app/agent.py` decides in this order:

1. If a confirmation is pending and the customer says a short Yes, Python calls `confirm_pending()` and reports that result.
2. If a confirmation is pending and the customer says a short No, Python discards the pending change.
3. If the customer asks to bypass eligibility after a failed check, Python refuses. A second override request returns the staff handoff message.
4. Otherwise the model must return one JSON action:
   - `tool` when a catalog fact, eligibility check, slot, or appointment change is needed
   - `ask` when a required fact is missing, such as age or a full name
   - `reply` when the tool result is enough to answer
   - `refuse` when the request must be rejected

The loop allows 6 tool calls in one turn. After that, the assistant asks the customer for one more message. Two consecutive tool failures also return the staff handoff message.

The model is instructed to ask when a tool returns missing information, and to say a booking happened only when `saved` is true. Those instructions are guidance. The write path still refuses an invalid save.

## 4. Business rules and data integrity

Prompt rules, in `app/agent.py` instructions:

- Do not invent prices, hours, slots, or services.
- Ask for missing facts.
- Do not say an appointment was booked, changed, or cancelled unless a tool result has `saved: true`.
- Do not treat two records with the same first name as the same person.
- Explain a policy error and do not claim the change was saved.

Python validations, which still run if the model ignores the prompt:

- `app/tools.py` checks eligibility from the service rules. Missing facts return `needs_information`. A failed check returns `ineligible`.
- `app/agent.py` refuses bypass phrases after a failed eligibility check.
- `app/scheduling.py` rejects past times, times under 2 hours away, times more than 60 days ahead, closed days, times outside 9:00 AM to 6:00 PM, and slots that break the 15-minute gap.
- The same file rejects cancel or reschedule within 24 hours, and rejects changes to cancelled or completed appointments.
- Prepare does not save. Confirm writes inside a transaction. A replacement is booked before the old appointment is cancelled. If the new booking fails, the old one stays.
- Eligibility is checked again in `_book_row()` before insert. `waive`, `override`, `force`, and `bypass` are rejected.
- A unique booked start time and an idempotency key stop a duplicate write.
- Cancel and list filters can be limited by `customer_id`.
- A new single-name booking creates a new customer row. Record lookup requires a full name.

## 5. Assumptions, limitations, and improvements

Assumptions:

- One counter is open, so a booked time cannot be given to another customer.
- The desk uses Harbor Civic Services hours: Monday to Friday, 9:00 AM to 6:00 PM, Asia/Dubai.
- A customer can book with a single name. Checking or changing a record needs a full name.

Limitations:

- Conversation memory is in process memory. A restart starts a new chat session. Saved appointments remain in SQLite.
- Two people with the same full name are separated by appointment number. There is no phone number or ID field.
- The model can still choose the wrong tool. The backend can refuse the write, but it cannot force the model to pick the right tool on the first try.
- Cursor Cloud Agents is slower than a normal chat completion API.
- There is no staff login, payment step, or real notification.

Improvements for a later version:

- Store a phone number or ID for customers who share a full name.
- Save conversation history across restarts.
- Use a chat-completions model for lower latency.
- Add a staff queue for the escalation message.
