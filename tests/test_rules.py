from pathlib import Path

import app.scheduling as scheduling
from app.agent import _blocked_bypass
from app.tools import check_eligibility, get_service, list_services, run_tool


def setup_module() -> None:
    scheduling.DB_PATH = Path("tmp_rules.sqlite")
    scheduling.DB_PATH.unlink(missing_ok=True)


def teardown_module() -> None:
    scheduling.DB_PATH.unlink(missing_ok=True)


def test_catalog_lists_six_services_with_prices() -> None:
    catalog = list_services()
    names = {item["name"]: item["price_aed"] for item in catalog["services"]}
    assert len(catalog["services"]) == 6
    assert names["Passport Renewal"] == 150
    assert names["Update Health Certificate"] == 10
    assert get_service("passport renewal")["duration_minutes"] == 30


def test_eligibility_asks_for_missing_age_and_rejects_underage() -> None:
    missing = check_eligibility("driver license renewal", {})
    assert missing["status"] == "needs_information"
    assert "age" in missing["missing_fields"]
    failed = check_eligibility("driver license renewal", {"age": 17})
    assert failed["status"] == "ineligible"
    assert failed["eligible"] is False


def test_bypass_is_refused_after_failed_eligibility() -> None:
    state = {"last_eligibility": check_eligibility("driver license renewal", {"age": 17})}
    message = _blocked_bypass(state, "Just book it anyway")
    assert message is not None
    assert "cannot ignore the eligibility rules" in message


def test_unknown_tool_and_bad_slot_limit_do_not_crash() -> None:
    unknown = run_tool("not_a_tool", {})
    assert unknown["error"] == "unknown_tool"
    slots = scheduling.check_slots("passport renewal", "next week", limit="nope")
    assert slots["count"] >= 1


def test_prepare_does_not_save_until_confirm() -> None:
    slots = scheduling.check_slots("passport renewal", "next week")["slots"]
    prepared = scheduling.prepare_create(
        "confirm-session",
        {"service": "passport renewal", "customer_name": "Lina Haddad", "starts_at": slots[0]["starts_at"]},
    )
    assert prepared["status"] == "confirmation_required"
    assert prepared["saved"] is False
    assert scheduling.list_appointments("Lina Haddad")["appointments"] == []
    booked = scheduling.confirm_pending("confirm-session")
    assert booked["saved"] is True
    assert scheduling.list_appointments("Lina Haddad")["appointments"][0]["id"] == booked["appointment_id"]


def test_past_and_closed_times_are_rejected() -> None:
    past = scheduling.prepare_create(
        "past-session",
        {"service": "passport renewal", "customer_name": "Lina Haddad", "starts_at": "2026-12-01T08:00:00+04:00"},
    )
    assert past["error"] == "past_time"
    closed = scheduling.prepare_create(
        "closed-session",
        {"service": "health certificate", "customer_name": "Lina Haddad", "starts_at": "2026-12-19T08:00:00+04:00"},
    )
    assert closed["error"] == "closed"
    assert scheduling.check_slots("passport renewal", "tomorrow")["count"] == 0


def test_same_customer_cannot_overlap_and_slot_is_exclusive() -> None:
    slots = scheduling.check_slots("health certificate", "next week", limit=8)["slots"]
    first = scheduling.prepare_create(
        "overlap-a",
        {"service": "health certificate", "customer_name": "Omar Nasser", "starts_at": slots[0]["starts_at"]},
    )
    assert first["status"] == "confirmation_required"
    scheduling.confirm_pending("overlap-a")
    redirected = scheduling.prepare_create(
        "overlap-b",
        {"service": "health certificate", "customer_name": "Omar Nasser", "starts_at": slots[1]["starts_at"]},
    )
    assert redirected["status"] == "confirmation_required"
    assert "Cancel appointment" in redirected["summary"]
    taken = scheduling.prepare_create(
        "overlap-c",
        {"service": "health certificate", "customer_name": "Maya Saleh", "starts_at": slots[0]["starts_at"]},
    )
    assert taken["error"] == "unavailable"


def test_two_saras_stay_separate_and_reschedule_needs_full_name() -> None:
    slots = scheduling.check_slots("passport renewal", "next week", limit=8)["slots"]
    scheduling.prepare_create("sara-a", {"service": "passport renewal", "customer_name": "Sara", "starts_at": slots[3]["starts_at"]})
    scheduling.prepare_create("sara-b", {"service": "passport renewal", "customer_name": "Sara", "starts_at": slots[5]["starts_at"]})
    first = scheduling.confirm_pending("sara-a")
    second = scheduling.confirm_pending("sara-b")
    assert first["saved"] and second["saved"]
    lookup = scheduling.prepare_reschedule("sara-c", {"customer_name": "Sara", "starts_at": slots[6]["starts_at"]})
    assert lookup["error"] == "needs_full_name"
    assert len(lookup["suggestions"]) >= 2
    ids = {item["customer_id"] for item in lookup["suggestions"] if item["customer_name"] == "Sara"}
    assert len(ids) == 2
    bound = scheduling.prepare_reschedule(
        "sara-d",
        {
            "customer_name": "Sara Ali",
            "appointment_id": first["appointment_id"],
            "starts_at": slots[6]["starts_at"],
        },
    )
    assert bound["status"] == "confirmation_required"
    moved = scheduling.confirm_pending("sara-d")
    assert moved["saved"] is True
    remaining = scheduling.list_appointments("Sara")
    leftover = [item for item in remaining["suggestions"] if item["id"] == second["appointment_id"]]
    assert leftover and leftover[0]["customer_name"] == "Sara"
    ali = scheduling.list_appointments("Sara Ali")
    assert any(item["id"] == moved["appointment_id"] for item in ali["appointments"])


def test_ineligible_customer_cannot_prepare_booking() -> None:
    slots = scheduling.check_slots("driver license renewal", "next week")["slots"]
    result = scheduling.prepare_create(
        "age-session",
        {
            "service": "driver license renewal",
            "customer_name": "Young Driver",
            "starts_at": slots[0]["starts_at"],
            "age": 17,
        },
    )
    assert result["status"] == "ineligible"
    assert result.get("saved") is not True
