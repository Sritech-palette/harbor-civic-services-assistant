"""Additional business rule tests, BR-01 through BR-11.

These checks are separate from the original core assessment scenarios in tests/test_rules.py.
"""

from datetime import datetime, timedelta
from pathlib import Path

import app.scheduling as scheduling
from app.agent import ESCALATION_MESSAGE, _blocked_bypass, _note_tool_result
from app.tools import check_eligibility


def setup_module() -> None:
    scheduling.DB_PATH = Path("tmp_defense.sqlite")
    scheduling.DB_PATH.unlink(missing_ok=True)
    scheduling.set_clock(datetime(2026, 12, 21, 8, 0, tzinfo=scheduling.TZ))


def teardown_module() -> None:
    scheduling.set_clock(None)
    scheduling.DB_PATH.unlink(missing_ok=True)


def test_br01_hours_and_turnaround_buffer() -> None:
    slots = scheduling.check_slots("passport renewal", "2026-12-21", limit=3)["slots"]
    assert slots[0]["starts_at"].startswith("2026-12-21T10:30:00")
    assert slots[0]["timezone"] == "Asia/Dubai (UTC+4)"
    gap = datetime.fromisoformat(slots[1]["starts_at"]) - datetime.fromisoformat(slots[0]["ends_at"])
    assert gap == timedelta(minutes=15)
    closed = scheduling.prepare_create(
        "br01-closed",
        {"service": "passport renewal", "customer_name": "Nora Hale", "starts_at": "2026-12-27T10:00:00+04:00"},
    )
    assert closed["error"] == "closed"
    assert closed["policy"] == "BR-01"
    prepared = scheduling.prepare_create(
        "br01-book",
        {"service": "passport renewal", "customer_name": "Nora Hale", "starts_at": "2026-12-21T12:00:00+04:00"},
    )
    assert prepared["status"] == "confirmation_required"
    scheduling.confirm_pending("br01-book")
    buffered = scheduling.prepare_create(
        "br01-buffer",
        {"service": "passport renewal", "customer_name": "Rami Cole", "starts_at": "2026-12-21T12:15:00+04:00"},
    )
    assert buffered["error"] == "unavailable"


def test_br02_lead_time_and_horizon() -> None:
    soon = scheduling.prepare_create(
        "br02-soon",
        {"service": "passport renewal", "customer_name": "Lead Tester", "starts_at": "2026-12-21T09:30:00+04:00"},
    )
    assert soon["error"] == "lead_time"
    assert soon["policy"] == "BR-02"
    far = scheduling.prepare_create(
        "br02-far",
        {"service": "passport renewal", "customer_name": "Lead Tester", "starts_at": "2027-03-22T10:00:00+04:00"},
    )
    assert far["error"] == "booking_horizon"


def test_br03_change_cutoff() -> None:
    prepared = scheduling.prepare_create(
        "br03-book",
        {"service": "health certificate", "customer_name": "Hana Yusuf", "starts_at": "2026-12-22T10:00:00+04:00"},
    )
    assert prepared["status"] == "confirmation_required"
    booked = scheduling.confirm_pending("br03-book")
    scheduling.set_clock(datetime(2026, 12, 22, 9, 0, tzinfo=scheduling.TZ))
    blocked = scheduling.prepare_cancel(
        "br03-cancel",
        {"customer_name": "Hana Yusuf", "appointment_id": booked["appointment_id"]},
    )
    assert blocked["error"] == "cutoff"
    assert blocked["policy"] == "BR-03"
    assert blocked["saved"] is False
    scheduling.set_clock(datetime(2026, 12, 21, 8, 0, tzinfo=scheduling.TZ))


def test_br04_timestamps_use_one_timezone() -> None:
    slots = scheduling.check_slots("passport renewal", "2026-12-23", limit=1)
    slot = slots["earliest"]
    assert slot["starts_at"].endswith("+04:00")
    assert slot["timezone"] == "Asia/Dubai (UTC+4)"
    assert "Asia/Dubai" in slot["label"]


def test_br05_idempotent_write_and_unique_slot() -> None:
    prepared = scheduling.prepare_create(
        "br05-book",
        {"service": "passport renewal", "customer_name": "Idem Potent", "starts_at": "2026-12-23T11:15:00+04:00"},
    )
    assert prepared["status"] == "confirmation_required"
    first = scheduling.confirm_pending("br05-book")
    second = scheduling.confirm_pending("br05-book")
    assert first["saved"] is True
    assert second["status"] == "nothing_pending"
    with scheduling._connect() as connection:
        replay = scheduling._book_row(
            connection,
            {
                "customer_name": "Idem Potent",
                "customer_id": scheduling.list_appointments("Idem Potent")["appointments"][0]["customer_id"],
                "service_id": "passport-renewal",
                "service_name": "Passport Renewal",
                "starts_at": "2026-12-23T11:15:00+04:00",
                "ends_at": "2026-12-23T11:45:00+04:00",
            },
            None,
        )
    assert replay["appointment_id"] == first["appointment_id"]
    rows = scheduling.list_appointments("Idem Potent")["appointments"]
    assert len(rows) == 1


def test_br06_terminal_status_cannot_be_rescheduled() -> None:
    prepared = scheduling.prepare_create(
        "br06-book",
        {"service": "passport renewal", "customer_name": "Lina Haddad", "starts_at": "2026-12-24T10:00:00+04:00"},
    )
    booked = scheduling.confirm_pending("br06-book")
    with scheduling._connect() as connection:
        connection.execute("UPDATE appointments SET status = 'completed' WHERE id = ?", (booked["appointment_id"],))
    blocked = scheduling.prepare_reschedule(
        "br06-move",
        {
            "service": "passport renewal",
            "customer_name": "Lina Haddad",
            "appointment_id": booked["appointment_id"],
            "starts_at": "2026-12-24T14:00:00+04:00",
        },
    )
    assert blocked["error"] == "invalid_transition"
    assert blocked["policy"] == "BR-06"


def test_br07_create_rechecks_eligibility_and_rejects_override() -> None:
    waived = scheduling.prepare_create(
        "br07-waive",
        {
            "service": "driver license renewal",
            "customer_name": "Young Driver",
            "starts_at": "2026-12-24T11:00:00+04:00",
            "age": 30,
            "waive": True,
        },
    )
    assert waived["error"] == "eligibility_locked"
    assert waived["policy"] == "BR-07"
    underage = scheduling.prepare_create(
        "br07-age",
        {
            "service": "driver license renewal",
            "customer_name": "Young Driver",
            "starts_at": "2026-12-24T11:00:00+04:00",
            "age": 17,
        },
    )
    assert underage["status"] == "ineligible"
    assert check_eligibility("driver license renewal", {"age": 17})["eligible"] is False


def test_br08_failed_replacement_keeps_original_appointment() -> None:
    original = scheduling.prepare_create(
        "br08-original",
        {"service": "passport renewal", "customer_name": "Maya Saleh", "starts_at": "2026-12-22T14:00:00+04:00"},
    )
    assert original["status"] == "confirmation_required"
    kept = scheduling.confirm_pending("br08-original")
    target = "2026-12-23T15:00:00+04:00"
    replacement = scheduling.prepare_cancel_and_book(
        "br08-swap",
        {
            "service": "passport renewal",
            "customer_name": "Maya Saleh",
            "appointment_id": kept["appointment_id"],
            "starts_at": target,
        },
    )
    assert replacement["status"] == "confirmation_required"
    other = scheduling.prepare_create(
        "br08-other",
        {"service": "passport renewal", "customer_name": "Omar Nasser", "starts_at": target},
    )
    assert scheduling.confirm_pending("br08-other")["saved"] is True
    failed = scheduling.confirm_pending("br08-swap")
    assert failed["saved"] is False
    still_there = scheduling.list_appointments("Maya Saleh")["appointments"]
    assert any(item["id"] == kept["appointment_id"] for item in still_there)


def test_br09_changed_pending_details_need_a_new_confirmation() -> None:
    first = scheduling.check_slots("passport renewal", "2026-12-24", limit=4)["slots"]
    scheduling.prepare_create(
        "br09",
        {"service": "passport renewal", "customer_name": "Sara Khan", "starts_at": first[0]["starts_at"]},
    )
    scheduling.prepare_create(
        "br09",
        {"service": "passport renewal", "customer_name": "Sara Khan", "starts_at": first[2]["starts_at"]},
    )
    pending = scheduling.get_pending("br09")
    assert pending["payload"]["confirmed"] is False
    assert pending["payload"]["starts_at"] == first[2]["starts_at"]
    booked = scheduling.confirm_pending("br09")
    assert booked["saved"] is True
    saved = scheduling.list_appointments("Sara Khan")["appointments"]
    assert saved[0]["starts_at"] == first[2]["starts_at"]
    assert first[0]["starts_at"] not in {item["starts_at"] for item in saved}


def test_br10_queries_do_not_cross_customers() -> None:
    mine = scheduling.list_appointments("Maya Saleh")["appointments"][0]
    other = scheduling.list_appointments("Omar Nasser")["appointments"][0]
    hidden = scheduling.list_appointments("Omar Nasser", customer_id=mine["customer_id"])
    assert hidden["appointments"] == []
    blocked = scheduling.prepare_cancel(
        "br10",
        {
            "customer_name": "Omar Nasser",
            "appointment_id": other["id"],
            "customer_id": mine["customer_id"],
        },
    )
    assert blocked["error"] == "ownership"
    assert blocked["policy"] == "BR-10"
    assert any(item["id"] == other["id"] for item in scheduling.list_appointments("Omar Nasser")["appointments"])


def test_br11_repeated_failures_escalate() -> None:
    state = {"last_eligibility": check_eligibility("driver license renewal", {"age": 17})}
    first = _blocked_bypass(state, "Just book it anyway")
    assert "cannot ignore the eligibility rules" in first
    second = _blocked_bypass(state, "Book it anyway")
    assert second == ESCALATION_MESSAGE
    failures = {}
    assert _note_tool_result(failures, {"error": "tool_failed"}) is None
    assert _note_tool_result(failures, {"error": "tool_failed"}) == ESCALATION_MESSAGE
