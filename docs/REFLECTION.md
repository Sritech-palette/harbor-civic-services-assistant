# Development reflection

## 1. Technical challenge and how it was resolved

Initially, I planned to use the Anthropic Claude API, but paid credit requirements and intermittent server congestion across free-tier alternatives made it unreliable for consistent testing. I pivoted to the Cursor Cloud Agents API (via app/cursor_api.py) using a swappable adapter pattern (app/llm.py) that also supports any OpenAI-compatible endpoint. While the Cursor API reliably handles tool calling and responses, it introduces noticeable latency per turn—something I would address in production by switching to a low-latency direct provider (e.g., streaming responses over an OpenAI-compatible or local API) with caching and timeout fallbacks.

The official Cursor Python SDK also did not run cleanly on this Windows machine: the sync client failed while waiting on a pipe, and the async client could not finish a run. The app now calls the Cursor Cloud Agents REST API from `app/cursor_api.py` with the system SSL context. A follow-up can return HTTP 409 while the previous run is still active, so `follow_up()` retries that busy response.

## 2. Approach considered and not used

A larger agent framework was considered and not used. The assessment needs the decision loop to be explainable: when the assistant asks, calls a tool, waits for confirmation, or refuses. That loop is in `app/agent.py`, and the booking rules are in `app/scheduling.py`. The official Cursor SDK was also set aside for the chat path after it failed on this machine. The REST client is smaller and is what the running app uses.

## 3. Issue found during testing

A live booking test asked to move an existing passport appointment to Wednesday afternoon. The model called create instead of reschedule, so a second appointment was saved and the first one stayed booked. The fix in `prepare_create()` treats a same-service request from the same full name, when that customer already has one appointment, as a reschedule.

A later name test showed that a unique customer name would merge two people who both booked as Sara. Customer names are no longer unique. A single-name booking creates a new customer row. Lookup, reschedule, and cancel ask for a full name and list the separate appointments.

On 19 December 2026, `tests/test_rules.py` failed because it used Saturday 19 December 2026 8:00 AM as a closed-day example. By the evening that time was already in the past, so the tool returned `past_time` instead of `closed`. The test now uses Sunday 20 December 2026, which is still closed and still in the future.

## 4. What to change for production

- Save conversation history outside process memory, so a restart does not drop the chat.
- Add a phone number or ID for customers who share a full name.
- Switch to a low-latency direct provider, with streaming, caching, and timeout fallbacks. The Cursor Cloud Agents API works, but each turn is slow.
- Put the staff handoff on a real queue, with a person who can finish the request.
- Add authentication before any appointment lookup, and keep API keys only in the server environment.
- Run the app behind HTTPS and keep SQLite backups. The current database file is local and is not committed.

## Swapping LLM Providers

Because `app/llm.py` uses a swappable adapter pattern, the assistant can run with either the Cursor Cloud Agents API (`CURSOR_API_KEY`) or any OpenAI-compatible provider (`LLM_API_KEY`). Changing the underlying model does **not** affect core correctness or safety all business rules (BR-01 through BR-11, past-date checks, overlap prevention, eligibility enforcement, confirmation gates, and SQLite transactions) are enforced deterministically in Python code. What may vary across models is **response latency** (direct OpenAI-compatible APIs are typically faster than the Cursor Cloud Agents API), **conversational tone**, and **tool-calling accuracy** on ambiguous or multi-action turns.
