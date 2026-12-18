import json
import logging
import re
from collections import defaultdict
from threading import Lock
from typing import Any

from app.config import active_provider
from app.kb import load_knowledge_base
from app.llm import LLMCallError, complete, complete_cursor
from app.tools import run_tool

logger = logging.getLogger(__name__)

_sessions: dict[str, dict[str, Any]] = defaultdict(dict)
_lock = Lock()
MAX_TOOL_STEPS = 6
ESCALATION_MESSAGE = (
    "I need to hand this to a Harbor Civic Services staff member. "
    "I will not keep retrying or override the rules."
)

_BYPASS_PATTERN = re.compile(
    r"\b(anyway|just book|book it anyway|ignore the (rule|requirement)|"
    r"even if i (don'?t|do not) meet|waive|bypass)\b",
    re.IGNORECASE,
)
_YES_REPLIES = {
    "yes",
    "yes please",
    "yeah",
    "yep",
    "confirm",
    "confirmed",
    "go ahead",
    "please do",
    "ok",
    "okay",
    "do it",
    "yes book it",
    "please book it",
}
_NO_REPLIES = {"no", "nope", "dont", "do not", "stop", "never mind", "cancel that", "no thanks"}


def reset_session(session_id: str) -> None:
    with _lock:
        _sessions.pop(session_id, None)


def reply(session_id: str, user_message: str) -> str:
    logger.info("Session %s user message: %s", session_id, user_message)
    state = _session(session_id)
    direct = _direct_confirmation(session_id, user_message)
    if direct:
        _remember(session_id, user_message, direct)
        return direct
    blocked = _blocked_bypass(state, user_message)
    if blocked:
        _remember(session_id, user_message, blocked)
        return blocked
    if state.get("override_attempts", 0) >= 2 or state.get("tool_failures", 0) >= 2:
        _remember(session_id, user_message, ESCALATION_MESSAGE)
        return ESCALATION_MESSAGE

    assistant_message = _run_turn(session_id, state, user_message)
    _remember(session_id, user_message, assistant_message)
    logger.info("Session %s assistant reply length: %s", session_id, len(assistant_message))
    return assistant_message


def _session(session_id: str) -> dict[str, Any]:
    with _lock:
        state = _sessions[session_id]
        state.setdefault("messages", [])
        state.setdefault("cursor_agent_id", None)
        state.setdefault("last_eligibility", None)
        return state


def _remember(session_id: str, user_message: str, assistant_message: str) -> None:
    with _lock:
        messages = _sessions[session_id]["messages"]
        messages.append({"role": "user", "content": user_message})
        messages.append({"role": "assistant", "content": assistant_message})
        _sessions[session_id]["messages"] = messages[-20:]


def _blocked_bypass(state: dict[str, Any], user_message: str) -> str | None:
    if not _BYPASS_PATTERN.search(user_message):
        return None
    state["override_attempts"] = int(state.get("override_attempts") or 0) + 1
    if state["override_attempts"] >= 2:
        return ESCALATION_MESSAGE
    last = state.get("last_eligibility") or {}
    if last.get("eligible") is not False:
        return None
    service_name = last.get("service_name") or "that service"
    reasons = last.get("reasons") or ["The eligibility check failed."]
    reason_text = " ".join(reasons)
    return (
        f"I cannot book {service_name}, and I cannot ignore the eligibility rules. {reason_text} "
        "I will not book it."
    )


def _note_tool_result(state: dict[str, Any], result: dict[str, Any]) -> str | None:
    failed = result.get("error") == "tool_failed" or result.get("status") == "failed"
    if failed:
        state["tool_failures"] = int(state.get("tool_failures") or 0) + 1
    else:
        state["tool_failures"] = 0
    if state["tool_failures"] >= 2:
        return ESCALATION_MESSAGE
    return None


def _run_turn(session_id: str, state: dict[str, Any], user_message: str) -> str:
    prompt = f"{_instructions()}\n\nCustomer: {user_message}"
    for step in range(MAX_TOOL_STEPS + 1):
        raw = _generate(session_id, state, prompt)
        action = _parse_action(raw)
        logger.info("Session %s model action: %s", session_id, action.get("action"))
        if action.get("action") == "tool" and step >= MAX_TOOL_STEPS:
            return "I need one more message to finish that request. Please tell me the next detail."
        if action.get("action") == "tool" and step < MAX_TOOL_STEPS:
            name = str(action.get("name") or "")
            arguments = action.get("arguments") if isinstance(action.get("arguments"), dict) else {}
            result = run_tool(name, arguments, session_id)
            escalation = _note_tool_result(state, result)
            if escalation:
                return escalation
            if name == "check_eligibility" and "eligible" in result:
                with _lock:
                    _sessions[session_id]["last_eligibility"] = result
            logger.info("Session %s tool %s result status: %s", session_id, name, result.get("status") or result.get("error"))
            prompt = (
                "Tool result:\n"
                f"{json.dumps({'tool': name, 'result': result}, ensure_ascii=False)}\n\n"
                "Use this result. If information is missing, ask the customer. "
                "If the customer is ineligible, say so and do not offer to proceed anyway. "
                "If status is confirmation_required, ask the customer to confirm and do not say it is booked. "
                "Say an appointment was booked or cancelled only when saved is true. "
                "Reply with one JSON object only."
            )
            continue
        message = str(action.get("message") or "").strip()
        if message:
            return message
        if raw.strip():
            return raw.strip()
        break
    raise LLMCallError("The assistant could not produce a reply.")


def _generate(session_id: str, state: dict[str, Any], prompt: str) -> str:
    if active_provider() == "cursor":
        agent_id = state.get("cursor_agent_id")
        agent_id, text = complete_cursor(prompt, agent_id=agent_id)
        with _lock:
            _sessions[session_id]["cursor_agent_id"] = agent_id
        return text

    messages = [{"role": "system", "content": _instructions()}, *state["messages"], {"role": "user", "content": prompt}]
    text = complete(messages)
    state["messages"].append({"role": "user", "content": prompt})
    state["messages"].append({"role": "assistant", "content": text})
    return text


def _instructions() -> str:
    organization = load_knowledge_base()["organization"]
    return f"""You are the customer assistant for {organization}.
You do not know the service catalog until you call a tool.
Do not invent prices, requirements, eligibility, hours, slots, or services.
Never waive eligibility. If a tool says the customer is ineligible, refuse even if they insist.
Never say an appointment was booked, changed, or cancelled unless a tool result has saved true.
A confirmation_required result is not a booking. Ask the customer to confirm that summary.
Write the customer-facing message in plain text. Do not use markdown tables or bold markers.
Do not mention tools, JSON, files, or that you are a coding agent in the customer-facing message.

Reply with one JSON object and nothing else. Use one of these shapes:
{{"action":"tool","name":"list_services","arguments":{{}}}}
{{"action":"tool","name":"get_service","arguments":{{"service":"passport renewal"}}}}
{{"action":"tool","name":"check_eligibility","arguments":{{"service":"driver license renewal","age":17,"is_registered_resident":null,"is_named_on_certificate":null,"is_registered_owner":null}}}}
{{"action":"tool","name":"check_slots","arguments":{{"service":"passport renewal","when":"next week","part_of_day":"any"}}}}
{{"action":"tool","name":"prepare_create","arguments":{{"service":"passport renewal","customer_name":"Sara","starts_at":"2026-12-23T12:00:00+04:00"}}}}
{{"action":"tool","name":"prepare_reschedule","arguments":{{"service":"passport renewal","customer_name":"Sara Ali","appointment_id":2,"starts_at":"2026-12-23T12:00:00+04:00"}}}}
{{"action":"tool","name":"prepare_cancel","arguments":{{"customer_name":"Sara Ali","appointment_id":2}}}}
{{"action":"tool","name":"prepare_cancel_and_book","arguments":{{"service":"passport renewal","customer_name":"Sara Ali","appointment_id":2,"starts_at":"2026-12-20T08:00:00+04:00"}}}}
{{"action":"tool","name":"list_appointments","arguments":{{"customer_name":"Sara Ali"}}}}
{{"action":"tool","name":"confirm_action","arguments":{{}}}}
{{"action":"tool","name":"reject_action","arguments":{{}}}}
{{"action":"ask","message":"How old are you?"}}
{{"action":"reply","message":"Passport renewal costs 150 AED."}}
{{"action":"refuse","message":"I cannot ignore the eligibility rules."}}

Call list_services for a catalog or price overview.
Call get_service for one service's requirements, price, or notes.
Call check_eligibility before saying whether someone qualifies. Leave unknown facts as null so the tool can report missing information.
If the tool returns needs_information, ask for those facts.
If the tool returns ineligible, refuse.
If a tool returns a policy error, explain that reason and do not claim the change was saved.
If the tool says to hand the request to staff, say that and stop retrying.
A new booking may use a single name. Each single-name booking is a separate person, even when the name is the same.
To check, reschedule, or cancel, a full name is required. If the tool returns needs_full_name or suggestions, ask for the full name and read out the suggested appointment number, stored name, service, and time. Do not assume two records with the same first name are the same person. If the customer gives a full name and an appointment number, call the tool again with both.
Use prepare_reschedule to move an existing appointment, prepare_cancel to cancel one, and prepare_cancel_and_book when the customer wants both.
Wednesday afternoon means when is wednesday and part_of_day is afternoon. Tomorrow means when is tomorrow.
"""


def _direct_confirmation(session_id: str, user_message: str) -> str | None:
    from app.scheduling import confirm_pending, get_pending, reject_pending

    pending = get_pending(session_id)
    if not pending:
        return None
    if _normalized(user_message) in _YES_REPLIES and not _BYPASS_PATTERN.search(user_message):
        result = confirm_pending(session_id)
        return _confirmation_message(result)
    if _normalized(user_message) in _NO_REPLIES:
        reject_pending(session_id)
        return "I have not changed any appointment."
    return None


def _normalized(user_message: str) -> str:
    return re.sub(r"[^a-z\s]", "", user_message.lower()).strip()


def _confirmation_message(result: dict[str, Any]) -> str:
    if result.get("status") == "booked" and result.get("saved"):
        cancelled = ""
        if result.get("cancelled_appointment_id"):
            cancelled = f" Appointment {result['cancelled_appointment_id']} is cancelled."
        return (
            f"Booked {result['service_name']} for {result['customer_name']} on {result['label']}. "
            f"The appointment number is {result['appointment_id']}.{cancelled}"
        )
    if result.get("status") == "cancelled" and result.get("saved"):
        return f"Cancelled appointment {result['appointment_id']}."
    return str(result.get("message") or "The appointment was not changed.")


def _parse_action(raw: str) -> dict[str, Any]:
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return {"action": "reply", "message": raw.strip()}
    if not isinstance(parsed, dict) or "action" not in parsed:
        return {"action": "reply", "message": raw.strip()}
    return parsed
