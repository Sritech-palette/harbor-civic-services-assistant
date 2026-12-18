import logging
from typing import Any

from app.kb import load_knowledge_base

logger = logging.getLogger(__name__)


def list_services() -> dict[str, Any]:
    kb = load_knowledge_base()
    return {
        "organization": kb["organization"],
        "currency": kb["currency"],
        "hours": kb.get("hours"),
        "services": [
            {
                "id": service["id"],
                "name": service["name"],
                "price_aed": service["price_aed"],
                "duration_minutes": service["duration_minutes"],
                "eligibility": service["eligibility"],
                "availability": service["availability"],
            }
            for service in kb["services"]
        ],
    }


def get_service(service: str) -> dict[str, Any]:
    match = _resolve_service(service)
    if match.get("error"):
        return match
    found = match["service"]
    return {
        "id": found["id"],
        "name": found["name"],
        "description": found["description"],
        "price_aed": found["price_aed"],
        "duration_minutes": found["duration_minutes"],
        "requirements": found["requirements"],
        "eligibility": found["eligibility"],
        "availability": found["availability"],
        "notes": found["notes"],
    }


def check_eligibility(service: str, facts: dict[str, Any] | None = None) -> dict[str, Any]:
    facts = facts or {}
    match = _resolve_service(service)
    if match.get("error"):
        return match
    found = match["service"]
    rules = found.get("rules") or {}
    missing: list[str] = []
    reasons: list[str] = []

    if "min_age" in rules:
        age = _as_int(facts.get("age"))
        if age is None:
            missing.append("age")
        elif age < int(rules["min_age"]):
            reasons.append(f"Customer must be at least {rules['min_age']} years old.")

    if rules.get("requires_registered_resident"):
        value = _as_bool(facts.get("is_registered_resident"))
        if value is None:
            missing.append("is_registered_resident")
        elif not value:
            reasons.append("Applicant must be a registered resident.")

    if rules.get("requires_named_on_certificate"):
        value = _as_bool(facts.get("is_named_on_certificate"))
        if value is None:
            missing.append("is_named_on_certificate")
        elif not value:
            reasons.append("Only the person named on the certificate can update it.")

    if rules.get("requires_registered_owner"):
        value = _as_bool(facts.get("is_registered_owner"))
        if value is None:
            missing.append("is_registered_owner")
        elif not value:
            reasons.append("Only the registered vehicle owner can complete this service.")

    if missing:
        status = "needs_information"
        eligible = None
    elif reasons:
        status = "ineligible"
        eligible = False
    else:
        status = "eligible"
        eligible = True

    return {
        "service_id": found["id"],
        "service_name": found["name"],
        "status": status,
        "eligible": eligible,
        "missing_fields": missing,
        "reasons": reasons,
        "policy": "Eligibility cannot be waived. Do not offer to book this service if status is ineligible.",
    }


def run_tool(name: str, arguments: dict[str, Any] | None = None, session_id: str = "") -> dict[str, Any]:
    try:
        return _run_tool(name, arguments or {}, session_id)
    except Exception:
        logger.exception("Tool %s failed", name)
        return {
            "error": "tool_failed",
            "saved": False,
            "message": "That action could not be completed. No appointment was changed.",
        }


def _run_tool(name: str, arguments: dict[str, Any], session_id: str) -> dict[str, Any]:
    if name == "list_services":
        return list_services()
    if name == "get_service":
        return get_service(str(arguments.get("service") or ""))
    if name == "check_eligibility":
        return check_eligibility(str(arguments.get("service") or ""), arguments)
    from app.scheduling import (
        check_slots,
        confirm_pending,
        list_appointments,
        prepare_cancel,
        prepare_cancel_and_book,
        prepare_create,
        prepare_reschedule,
        reject_pending,
    )

    if name == "check_slots":
        return check_slots(
            str(arguments.get("service") or ""),
            str(arguments.get("when") or "next week"),
            str(arguments.get("part_of_day") or "any"),
            arguments.get("limit", 5),
        )
    if name == "list_appointments":
        return list_appointments(
            str(arguments.get("customer_name") or ""),
            arguments.get("customer_id"),
        )
    if name == "prepare_create":
        return prepare_create(session_id, arguments)
    if name == "prepare_reschedule":
        return prepare_reschedule(session_id, arguments)
    if name == "prepare_cancel":
        return prepare_cancel(session_id, arguments)
    if name == "prepare_cancel_and_book":
        return prepare_cancel_and_book(session_id, arguments)
    if name == "confirm_action":
        return confirm_pending(session_id)
    if name == "reject_action":
        return reject_pending(session_id)
    return {"error": "unknown_tool", "saved": False, "message": f"Unknown tool: {name}"}


def _resolve_service(query: str) -> dict[str, Any]:
    needle = " ".join(query.lower().replace("-", " ").split())
    if not needle:
        return {"error": "missing_service", "message": "A service name is required."}

    services = load_knowledge_base()["services"]
    exact = [
        service
        for service in services
        if needle in {service["id"].replace("-", " "), service["name"].lower()}
    ]
    if len(exact) == 1:
        return {"service": exact[0]}

    partial = [
        service
        for service in services
        if needle in service["name"].lower() or needle in service["id"].replace("-", " ")
    ]
    if len(partial) == 1:
        return {"service": partial[0]}
    if len(partial) > 1:
        return {
            "error": "ambiguous_service",
            "message": "More than one service matches that name.",
            "matches": [service["name"] for service in partial],
        }
    return {"error": "unknown_service", "message": "That service is not in the catalog."}


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return None
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "yes", "y"}:
            return True
        if normalized in {"false", "no", "n"}:
            return False
    return None
