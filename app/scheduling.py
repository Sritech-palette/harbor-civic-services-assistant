import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from typing import Any

from app.config import BASE_DIR
from app.tools import check_eligibility, _resolve_service

TZ = timezone(timedelta(hours=4))
TZ_LABEL = "Asia/Dubai (UTC+4)"
OPEN = time(9, 0)
CLOSE = time(18, 0)
WORKDAYS = {0, 1, 2, 3, 4}
BUFFER = timedelta(minutes=15)
LEAD_TIME = timedelta(hours=2)
BOOKING_HORIZON = timedelta(days=60)
CHANGE_CUTOFF = timedelta(hours=24)
ACTIVE_STATUS = "booked"
TERMINAL_STATUSES = {"cancelled", "completed"}
_clock_value: datetime | None = None
WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
DB_PATH = BASE_DIR / "data" / "harbor.sqlite"


def now() -> datetime:
    if _clock_value is not None:
        return _clock_value
    return datetime.now(TZ)


def set_clock(value: datetime | None) -> None:
    global _clock_value
    _clock_value = value


def init_db() -> None:
    with _connect():
        return


def check_slots(service: str, when: str = "next week", part_of_day: str = "any", limit: Any = 5) -> dict[str, Any]:
    match = _resolve_service(service)
    if match.get("error"):
        return match
    found = match["service"]
    window = _parse_window(when, part_of_day)
    if window.get("error"):
        return window
    slots = _open_slots(found, window["start"], window["end"], window["part"])
    try:
        shown_limit = max(1, int(limit or 5))
    except (TypeError, ValueError):
        shown_limit = 5
    shown = slots[:shown_limit]
    return {
        "service_id": found["id"],
        "service_name": found["name"],
        "window": window["label"],
        "part_of_day": window["part"],
        "count": len(shown),
        "slots": [_slot_payload(start, end) for start, end in shown],
        "earliest": _slot_payload(*shown[0]) if shown else None,
    }


def list_appointments(customer_name: str, customer_id: Any = None) -> dict[str, Any]:
    name = customer_name.strip()
    if not name:
        return {"error": "missing_customer", "message": "A customer name is required."}
    full_name = _require_full_name(name)
    if full_name:
        return full_name
    exact = _active_appointments(name)
    if customer_id is not None:
        exact = [item for item in exact if item["customer_id"] == int(customer_id)]
    if exact:
        return {
            "customer_name": name,
            "appointments": exact,
            "note": "Only records stored under this exact full name are included.",
        }
    first = _name_parts(name)[0]
    suggestions = [
        item
        for item in _suggest_by_first_name(first)
        if not _is_full_name(item["customer_name"])
    ]
    return {
        "customer_name": name,
        "appointments": [],
        "suggestions": suggestions,
        "note": "No record is stored under this exact full name. The suggestions were booked under the first name only and are separate people. Ask which appointment number is theirs.",
    }


def prepare_create(session_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    customer_name = str(arguments.get("customer_name") or "").strip()
    if not customer_name:
        return {"error": "missing_customer", "message": "A customer name is required before booking."}
    arguments = dict(arguments)
    if not _is_full_name(customer_name):
        arguments["new_customer"] = True
        return _prepare(session_id, "create", arguments, cancel_id=None)
    if arguments.get("new_customer"):
        return _prepare(session_id, "create", arguments, cancel_id=None)
    people = _customer_ids_named(customer_name)
    if len(people) > 1:
        return {
            "error": "multiple_people",
            "status": "needs_information",
            "suggestions": _active_appointments(customer_name),
            "message": "More than one customer is stored under this full name. Ask whether this is a new person or which appointment number is theirs.",
        }
    if len(people) == 1:
        match = _resolve_service(str(arguments.get("service") or ""))
        if match.get("service"):
            same_service = [
                item
                for item in _appointments_for_customer(people[0])
                if item["service_id"] == match["service"]["id"]
            ]
            if len(same_service) == 1:
                arguments["appointment_id"] = same_service[0]["id"]
                arguments["customer_id"] = people[0]
                return prepare_reschedule(session_id, arguments)
    return _prepare(session_id, "create", arguments, cancel_id=None)


def prepare_reschedule(session_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    identified = _identify_record(arguments)
    if identified.get("error"):
        return identified
    appointment = identified["appointment"]
    blocked = _change_blocked(appointment)
    if blocked:
        return blocked
    arguments = dict(arguments)
    arguments["customer_id"] = appointment["customer_id"]
    arguments["update_name"] = identified.get("update_name", False)
    arguments.setdefault("service", appointment["service_id"])
    return _prepare(session_id, "reschedule", arguments, cancel_id=appointment["id"])


def prepare_cancel(session_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    identified = _identify_record(arguments)
    if identified.get("error"):
        return identified
    appointment = identified["appointment"]
    blocked = _change_blocked(appointment)
    if blocked:
        return blocked
    customer_name = str(arguments.get("customer_name") or "").strip()
    summary = f"Cancel {appointment['service_name']} for {customer_name} on {appointment['label']}."
    payload = {
        "customer_name": customer_name,
        "customer_id": appointment["customer_id"],
        "appointment_id": appointment["id"],
        "update_name": identified.get("update_name", False),
    }
    _save_pending(session_id, "cancel", payload, summary)
    return {"status": "confirmation_required", "summary": summary, "saved": False}


def prepare_cancel_and_book(session_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    identified = _identify_record(arguments)
    if identified.get("error"):
        return identified
    appointment = identified["appointment"]
    blocked = _change_blocked(appointment)
    if blocked:
        return blocked
    arguments = dict(arguments)
    arguments["customer_id"] = appointment["customer_id"]
    arguments["update_name"] = identified.get("update_name", False)
    return _prepare(session_id, "cancel_and_book", arguments, cancel_id=appointment["id"])


def confirm_pending(session_id: str) -> dict[str, Any]:
    pending = _get_pending(session_id)
    if not pending:
        return {"status": "nothing_pending", "saved": False, "message": "There is no appointment change waiting for confirmation."}
    payload = pending["payload"]
    action = pending["action_type"]
    try:
        with _connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if payload.get("update_name") and payload.get("customer_id"):
                connection.execute(
                    "UPDATE customers SET name = ? WHERE id = ?",
                    (payload["customer_name"], int(payload["customer_id"])),
                )
            if action == "cancel":
                result = _cancel_row(connection, int(payload["appointment_id"]), int(payload["customer_id"]))
            else:
                result = _book_row(connection, payload, exclude_id=payload.get("cancel_appointment_id"))
                if result.get("saved") and payload.get("cancel_appointment_id"):
                    cancelled = _cancel_row(
                        connection,
                        int(payload["cancel_appointment_id"]),
                        int(payload["customer_id"]),
                    )
                    if not cancelled.get("saved"):
                        result = {
                            "status": "failed",
                            "saved": False,
                            "error": "rollback",
                            "policy": "BR-08",
                            "message": "The new appointment could not replace the existing one, so nothing was changed.",
                        }
                    else:
                        result["cancelled_appointment_id"] = payload["cancel_appointment_id"]
            if result.get("saved"):
                connection.execute("DELETE FROM pending_actions WHERE session_id = ?", (session_id,))
                connection.execute("COMMIT")
            else:
                connection.execute("ROLLBACK")
    except sqlite3.Error as exc:
        return {"status": "failed", "saved": False, "message": f"The appointment was not saved. {exc}"}
    return result


def reject_pending(session_id: str) -> dict[str, Any]:
    with _connect() as connection:
        connection.execute("DELETE FROM pending_actions WHERE session_id = ?", (session_id,))
    return {"status": "discarded", "saved": False, "message": "No appointment was changed."}


def get_pending(session_id: str) -> dict[str, Any] | None:
    return _get_pending(session_id)


def _prepare(session_id: str, action: str, arguments: dict[str, Any], cancel_id: int | None) -> dict[str, Any]:
    customer_name = str(arguments.get("customer_name") or "").strip()
    if not customer_name:
        return {"error": "missing_customer", "message": "A customer name is required before booking."}
    locked = _eligibility_override(arguments)
    if locked:
        return locked
    match = _resolve_service(str(arguments.get("service") or ""))
    if match.get("error"):
        return match
    found = match["service"]
    eligibility = check_eligibility(found["name"], arguments)
    if eligibility.get("status") != "eligible":
        return eligibility
    try:
        start = datetime.fromisoformat(str(arguments.get("starts_at"))).astimezone(TZ)
    except (TypeError, ValueError):
        return {"error": "invalid_time", "message": "Choose one of the offered appointment times."}
    end = start + timedelta(minutes=int(found["duration_minutes"]))
    customer_id = arguments.get("customer_id")
    problem = _booking_problem(found, start, end, customer_id, cancel_id)
    if problem:
        return problem
    summary = f"Book {found['name']} for {customer_name} on {_label(start, end)}."
    if cancel_id:
        summary = f"Cancel appointment {cancel_id} and {summary[0].lower()}{summary[1:]}"
    payload = {
        "customer_name": customer_name,
        "customer_id": int(customer_id) if customer_id else None,
        "new_customer": bool(arguments.get("new_customer") or not customer_id),
        "update_name": bool(arguments.get("update_name")),
        "confirmed": False,
        "service_id": found["id"],
        "service_name": found["name"],
        "starts_at": start.isoformat(),
        "ends_at": end.isoformat(),
        "timezone": TZ_LABEL,
        "cancel_appointment_id": cancel_id,
        "age": arguments.get("age"),
        "is_registered_resident": arguments.get("is_registered_resident"),
        "is_named_on_certificate": arguments.get("is_named_on_certificate"),
        "is_registered_owner": arguments.get("is_registered_owner"),
    }
    _save_pending(session_id, action, payload, summary)
    return {"status": "confirmation_required", "summary": summary, "saved": False}


def _booking_problem(
    service: dict[str, Any],
    start: datetime,
    end: datetime,
    customer_id: Any,
    exclude_id: int | None,
    connection: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    current = now()
    if start <= current:
        return {"error": "past_time", "saved": False, "policy": "BR-02", "message": "Appointments cannot be booked in the past."}
    if start < current + LEAD_TIME:
        return {
            "error": "lead_time",
            "saved": False,
            "policy": "BR-02",
            "message": "Appointments need at least 2 hours notice.",
        }
    if start > current + BOOKING_HORIZON:
        return {
            "error": "booking_horizon",
            "saved": False,
            "policy": "BR-02",
            "message": "Appointments cannot be booked more than 60 days ahead.",
        }
    if start.weekday() not in WORKDAYS or not _fits_hours(start, end):
        return {
            "error": "closed",
            "saved": False,
            "policy": "BR-01",
            "message": "That time is outside Monday to Friday, 9:00 AM to 6:00 PM Asia/Dubai (UTC+4).",
        }
    if _slot_taken(start, end, exclude_id, connection):
        return {
            "error": "unavailable",
            "saved": False,
            "policy": "BR-01",
            "message": "That time is no longer available. Appointments need a 15-minute gap.",
        }
    if customer_id and _customer_overlap(int(customer_id), start, end, exclude_id, connection):
        return {"error": "overlap", "saved": False, "message": "That customer already has an overlapping appointment."}
    return None


def _book_row(connection: sqlite3.Connection, payload: dict[str, Any], exclude_id: int | None) -> dict[str, Any]:
    locked = _eligibility_override(payload)
    if locked:
        return locked
    match = _resolve_service(payload["service_id"])
    eligibility = check_eligibility(match["service"]["name"], payload)
    if eligibility.get("status") != "eligible":
        eligibility["saved"] = False
        eligibility["policy"] = "BR-07"
        return eligibility
    start = datetime.fromisoformat(payload["starts_at"]).astimezone(TZ)
    end = datetime.fromisoformat(payload["ends_at"]).astimezone(TZ)
    customer_id = payload.get("customer_id")
    if customer_id:
        customer_id = int(customer_id)
        idempotency_key = _idempotency_key(customer_id, payload["service_id"], start.isoformat())
        existing = connection.execute(
            "SELECT id FROM appointments WHERE idempotency_key = ? AND status = 'booked'",
            (idempotency_key,),
        ).fetchone()
        if existing:
            return _saved_booking(int(existing["id"]), payload, start, end)
    else:
        customer_id = _insert_customer(connection, payload["customer_name"])
        idempotency_key = _idempotency_key(customer_id, payload["service_id"], start.isoformat())
    problem = _booking_problem(match["service"], start, end, customer_id, exclude_id, connection)
    if problem:
        problem["saved"] = False
        return problem
    try:
        cursor = connection.execute(
            """
            INSERT INTO appointments (customer_id, service_id, starts_at, ends_at, status, created_at, idempotency_key)
            VALUES (?, ?, ?, ?, 'booked', ?, ?)
            """,
            (customer_id, payload["service_id"], start.isoformat(), end.isoformat(), now().isoformat(), idempotency_key),
        )
    except sqlite3.IntegrityError:
        return {
            "error": "unavailable",
            "saved": False,
            "policy": "BR-05",
            "message": "That time was just booked. No duplicate appointment was saved.",
        }
    return _saved_booking(int(cursor.lastrowid), payload, start, end)


def _saved_booking(appointment_id: int, payload: dict[str, Any], start: datetime, end: datetime) -> dict[str, Any]:
    return {
        "status": "booked",
        "saved": True,
        "appointment_id": appointment_id,
        "service_name": payload["service_name"],
        "customer_name": payload["customer_name"],
        "label": _label(start, end),
        "timezone": TZ_LABEL,
    }


def _cancel_row(connection: sqlite3.Connection, appointment_id: int, customer_id: int) -> dict[str, Any]:
    row = connection.execute(
        "SELECT id, status, customer_id, starts_at FROM appointments WHERE id = ? AND customer_id = ?",
        (appointment_id, customer_id),
    ).fetchone()
    if row is None:
        return {
            "status": "failed",
            "saved": False,
            "error": "ownership",
            "policy": "BR-10",
            "message": "That appointment was not found for this customer.",
        }
    if row["status"] != ACTIVE_STATUS:
        return {
            "status": "failed",
            "saved": False,
            "error": "invalid_transition",
            "policy": "BR-06",
            "message": "A cancelled or completed appointment cannot be changed.",
        }
    connection.execute(
        "UPDATE appointments SET status = 'cancelled' WHERE id = ? AND customer_id = ? AND status = 'booked'",
        (appointment_id, customer_id),
    )
    return {"status": "cancelled", "saved": True, "appointment_id": appointment_id}


def _open_slots(service: dict[str, Any], start_day, end_day, part: str) -> list[tuple[datetime, datetime]]:
    duration = timedelta(minutes=int(service["duration_minutes"]))
    step = duration + BUFFER
    slots: list[tuple[datetime, datetime]] = []
    day = start_day
    current = now()
    earliest = current + LEAD_TIME
    latest = current + BOOKING_HORIZON
    while day <= end_day:
        if day.weekday() in WORKDAYS:
            cursor = datetime.combine(day, OPEN, TZ)
            closing = datetime.combine(day, CLOSE, TZ)
            while cursor + duration <= closing:
                end = cursor + duration
                if earliest <= cursor <= latest and _part_matches(cursor, part) and not _slot_taken(cursor, end, None):
                    slots.append((cursor, end))
                cursor += step
        day += timedelta(days=1)
    return slots


def _parse_window(when: str, part_of_day: str) -> dict[str, Any]:
    text = " ".join(when.lower().split())
    part = part_of_day.lower().strip() or "any"
    if "afternoon" in text:
        part = "afternoon"
    elif "morning" in text:
        part = "morning"
    if part not in {"any", "morning", "afternoon"}:
        part = "any"
    today = now().date()
    for name, weekday in WEEKDAYS.items():
        if name in text:
            start = _next_date(today, weekday)
            return {"start": start, "end": start, "part": part, "label": start.isoformat()}
    if "tomorrow" in text:
        day = today + timedelta(days=1)
        return {"start": day, "end": day, "part": part, "label": day.isoformat()}
    if "today" in text:
        return {"start": today, "end": today, "part": part, "label": today.isoformat()}
    if "next week" in text or text in {"", "earliest"}:
        sunday = _next_date(today, 6)
        if sunday == today:
            sunday += timedelta(days=7)
        thursday = sunday + timedelta(days=4)
        return {"start": sunday, "end": thursday, "part": part, "label": f"{sunday.isoformat()} to {thursday.isoformat()}"}
    try:
        day = datetime.fromisoformat(text).date()
    except ValueError:
        return {"error": "unclear_time", "message": "Ask the customer for a day or part of day."}
    return {"start": day, "end": day, "part": part, "label": day.isoformat()}


def _next_date(today, weekday: int):
    days = (weekday - today.weekday()) % 7
    return today + timedelta(days=days)


def _part_matches(start: datetime, part: str) -> bool:
    if part == "morning":
        return start.hour < 12
    if part == "afternoon":
        return start.hour >= 12
    return True


def _fits_hours(start: datetime, end: datetime) -> bool:
    opening = datetime.combine(start.date(), OPEN, TZ)
    closing = datetime.combine(start.date(), CLOSE, TZ)
    return start >= opening and end <= closing and start.date() == end.date()


def _slot_taken(
    start: datetime,
    end: datetime,
    exclude_id: int | None,
    connection: sqlite3.Connection | None = None,
) -> bool:
    query = """
        SELECT id, starts_at, ends_at FROM appointments
        WHERE status = 'booked'
    """

    def matches(conn: sqlite3.Connection) -> bool:
        rows = conn.execute(query).fetchall()
        return any(_blocked_by_buffer(start, end, row) and row["id"] != exclude_id for row in rows)

    if connection is not None:
        return matches(connection)
    with _connect() as conn:
        return matches(conn)


def _customer_overlap(
    customer_id: int,
    start: datetime,
    end: datetime,
    exclude_id: int | None,
    connection: sqlite3.Connection | None = None,
) -> bool:
    query = """
        SELECT id, starts_at, ends_at FROM appointments
        WHERE status = 'booked' AND customer_id = ?
    """

    def matches(conn: sqlite3.Connection) -> bool:
        rows = conn.execute(query, (customer_id,)).fetchall()
        return any(row["id"] != exclude_id and _overlaps(start, end, row) for row in rows)

    if connection is not None:
        return matches(connection)
    with _connect() as conn:
        return matches(conn)


def _overlaps(start: datetime, end: datetime, row: sqlite3.Row | dict[str, Any]) -> bool:
    other_start = datetime.fromisoformat(row["starts_at"]).astimezone(TZ)
    other_end = datetime.fromisoformat(row["ends_at"]).astimezone(TZ)
    return start < other_end and other_start < end


def _blocked_by_buffer(start: datetime, end: datetime, row: sqlite3.Row | dict[str, Any]) -> bool:
    other_start = datetime.fromisoformat(row["starts_at"]).astimezone(TZ)
    other_end = datetime.fromisoformat(row["ends_at"]).astimezone(TZ)
    return start < other_end + BUFFER and other_start < end + BUFFER


def _active_appointments(customer_name: str) -> list[dict[str, Any]]:
    if not customer_name:
        return []
    return [
        item
        for item in _booked_appointments()
        if item["customer_name"].lower() == customer_name.lower()
    ]


def _choose_appointment(existing: list[dict[str, Any]], appointment_id: Any) -> dict[str, Any]:
    if not existing:
        return {"error": "no_appointment", "message": "That customer has no active appointment."}
    if appointment_id:
        for item in existing:
            if str(item["id"]) == str(appointment_id):
                return {"appointment": item}
        return {"error": "unknown_appointment", "message": "That appointment was not found."}
    if len(existing) > 1:
        return {"error": "multiple_appointments", "appointments": existing, "message": "Ask which appointment to change."}
    return {"appointment": existing[0]}


def _appointment_payload(row: sqlite3.Row) -> dict[str, Any]:
    start = datetime.fromisoformat(row["starts_at"]).astimezone(TZ)
    end = datetime.fromisoformat(row["ends_at"]).astimezone(TZ)
    match = _resolve_service(row["service_id"])
    name = match["service"]["name"] if match.get("service") else row["service_id"]
    return {
        "id": row["id"],
        "customer_id": row["customer_id"],
        "customer_name": row["customer_name"],
        "service_id": row["service_id"],
        "service_name": name,
        "starts_at": start.isoformat(),
        "ends_at": end.isoformat(),
        "status": row["status"] if "status" in row.keys() else ACTIVE_STATUS,
        "label": _label(start, end),
        "timezone": TZ_LABEL,
    }


def _slot_payload(start: datetime, end: datetime) -> dict[str, str]:
    return {
        "starts_at": start.isoformat(),
        "ends_at": end.isoformat(),
        "label": _label(start, end),
        "timezone": TZ_LABEL,
    }


def _label(start: datetime, end: datetime) -> str:
    clock = start.strftime("%A %d %B %Y %I:%M %p").replace(" 0", " ")
    return f"{clock} {TZ_LABEL}"


def _save_pending(session_id: str, action: str, payload: dict[str, Any], summary: str) -> None:
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO pending_actions (session_id, action_type, payload, summary, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                action_type = excluded.action_type,
                payload = excluded.payload,
                summary = excluded.summary,
                created_at = excluded.created_at
            """,
            (session_id, action, json.dumps(payload), summary, now().isoformat()),
        )


def _get_pending(session_id: str) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT action_type, payload, summary FROM pending_actions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    if row is None:
        return None
    return {"action_type": row["action_type"], "payload": json.loads(row["payload"]), "summary": row["summary"]}


def _identify_record(arguments: dict[str, Any]) -> dict[str, Any]:
    customer_name = str(arguments.get("customer_name") or "").strip()
    if not customer_name:
        return {"error": "missing_customer", "message": "A customer name is required."}
    full_name = _require_full_name(customer_name)
    if full_name:
        return full_name
    appointment_id = arguments.get("appointment_id")
    if appointment_id:
        appointment = _appointment_by_id(appointment_id, include_inactive=True)
        if not appointment:
            return {"error": "unknown_appointment", "message": "That appointment was not found."}
        requested_customer = arguments.get("customer_id")
        if requested_customer is not None and int(requested_customer) != appointment["customer_id"]:
            return {
                "error": "ownership",
                "policy": "BR-10",
                "saved": False,
                "message": "That appointment belongs to a different customer.",
            }
        if not _names_match(appointment["customer_name"], customer_name):
            return {
                "error": "different_person",
                "message": "That appointment belongs to a different record. Do not change it.",
                "suggestions": [appointment],
            }
        transition = _change_blocked(appointment)
        if transition:
            return transition
        return {"appointment": appointment, "update_name": not _is_full_name(appointment["customer_name"])}
    exact = _active_appointments(customer_name)
    if len(exact) == 1:
        return {"appointment": exact[0], "update_name": False}
    if len(exact) > 1:
        return {
            "error": "multiple_people",
            "status": "needs_information",
            "suggestions": exact,
            "message": "More than one separate record uses this full name. Ask which appointment number is theirs.",
        }
    first = _name_parts(customer_name)[0]
    suggestions = [
        item
        for item in _suggest_by_first_name(first)
        if not _is_full_name(item["customer_name"])
    ]
    return {
        "error": "unconfirmed_record",
        "status": "needs_information",
        "suggestions": suggestions,
        "message": "No record is stored under this full name. The suggestions were booked under the first name only and are separate people. Ask which appointment number is theirs.",
    }


def _require_full_name(name: str) -> dict[str, Any] | None:
    if _is_full_name(name):
        return None
    return {
        "error": "needs_full_name",
        "status": "needs_information",
        "missing_fields": ["full_name"],
        "suggestions": _suggest_by_first_name(name),
        "message": "Ask for the customer's full name before checking or changing a record. Suggest the separate appointments below. Do not treat them as the same person.",
    }


def _is_full_name(name: str) -> bool:
    parts = _name_parts(name)
    return len(parts) >= 2 and all(len(part) >= 2 for part in parts)


def _name_parts(name: str) -> list[str]:
    return [re.sub(r"[^A-Za-z]", "", part) for part in re.split(r"\s+", name.strip()) if part]


def _names_match(stored_name: str, given_name: str) -> bool:
    if stored_name.lower() == given_name.lower():
        return True
    stored_parts = _name_parts(stored_name)
    given_parts = _name_parts(given_name)
    return len(stored_parts) == 1 and stored_parts[0].lower() == given_parts[0].lower()


def _suggest_by_first_name(name: str) -> list[dict[str, Any]]:
    parts = _name_parts(name)
    if not parts:
        return []
    first = parts[0].lower()
    suggestions = []
    for item in _booked_appointments():
        parts = _name_parts(item["customer_name"])
        if parts and parts[0].lower() == first:
            suggestions.append(item)
    return suggestions


def _customer_ids_named(name: str) -> list[int]:
    ids = []
    seen = set()
    for item in _active_appointments(name):
        if item["customer_id"] not in seen:
            seen.add(item["customer_id"])
            ids.append(item["customer_id"])
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id FROM customers WHERE lower(name) = lower(?)",
            (name,),
        ).fetchall()
    for row in rows:
        if row["id"] not in seen:
            ids.append(row["id"])
    return ids


def _appointments_for_customer(customer_id: int) -> list[dict[str, Any]]:
    return [item for item in _booked_appointments() if item["customer_id"] == customer_id]


def _appointment_by_id(appointment_id: Any, include_inactive: bool = False) -> dict[str, Any] | None:
    rows = _all_appointments() if include_inactive else _booked_appointments()
    for item in rows:
        if str(item["id"]) == str(appointment_id):
            return item
    return None


def _booked_appointments() -> list[dict[str, Any]]:
    return [item for item in _all_appointments() if item["status"] == ACTIVE_STATUS]


def _all_appointments() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT appointments.id, appointments.customer_id, customers.name AS customer_name,
                   appointments.service_id, appointments.starts_at, appointments.ends_at,
                   appointments.status
            FROM appointments
            JOIN customers ON customers.id = appointments.customer_id
            ORDER BY appointments.starts_at
            """
        ).fetchall()
    return [_appointment_payload(row) for row in rows]


def _insert_customer(connection: sqlite3.Connection, name: str) -> int:
    cursor = connection.execute("INSERT INTO customers (name) VALUES (?)", (name,))
    return int(cursor.lastrowid)


@contextmanager
def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            service_id TEXT NOT NULL,
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(id)
        );
        CREATE TABLE IF NOT EXISTS pending_actions (
            session_id TEXT PRIMARY KEY,
            action_type TEXT NOT NULL,
            payload TEXT NOT NULL,
            summary TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    _separate_customer_names(connection)
    _ensure_defense_schema(connection)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _separate_customer_names(connection: sqlite3.Connection) -> None:
    row = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'customers'").fetchone()
    if row is None or "UNIQUE" not in str(row["sql"]).upper():
        return
    connection.executescript(
        """
        CREATE TABLE customers_separate (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        );
        INSERT INTO customers_separate (id, name) SELECT id, name FROM customers;
        DROP TABLE customers;
        ALTER TABLE customers_separate RENAME TO customers;
        """
    )


def _ensure_defense_schema(connection: sqlite3.Connection) -> None:
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(appointments)")}
    if "idempotency_key" not in columns:
        connection.execute("ALTER TABLE appointments ADD COLUMN idempotency_key TEXT")
    connection.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS appointments_idempotency
        ON appointments(idempotency_key)
        WHERE idempotency_key IS NOT NULL
        """
    )
    connection.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS appointments_booked_start
        ON appointments(starts_at)
        WHERE status = 'booked'
        """
    )


def _eligibility_override(arguments: dict[str, Any]) -> dict[str, Any] | None:
    if any(arguments.get(flag) for flag in ("waive", "override", "force", "bypass")):
        return {
            "error": "eligibility_locked",
            "status": "ineligible",
            "eligible": False,
            "saved": False,
            "policy": "BR-07",
            "message": "Eligibility is checked again before saving and cannot be waived.",
        }
    return None


def _change_blocked(appointment: dict[str, Any]) -> dict[str, Any] | None:
    if appointment.get("status") in TERMINAL_STATUSES:
        return {
            "error": "invalid_transition",
            "saved": False,
            "policy": "BR-06",
            "message": "A cancelled or completed appointment cannot be rescheduled or cancelled again.",
        }
    start = datetime.fromisoformat(appointment["starts_at"]).astimezone(TZ)
    if start - now() < CHANGE_CUTOFF:
        return {
            "error": "cutoff",
            "saved": False,
            "policy": "BR-03",
            "message": "Appointments cannot be cancelled or rescheduled within 24 hours of the start time.",
        }
    return None


def _idempotency_key(customer_id: int, service_id: str, starts_at: str) -> str:
    return f"{customer_id}|{service_id}|{starts_at}"
