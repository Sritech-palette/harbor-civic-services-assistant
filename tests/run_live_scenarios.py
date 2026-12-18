import json
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8000"
OUT = Path("tests/live_results.json")


def post(path: str, payload: dict) -> dict:
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read().decode("utf-8"))


def chat(session_id: str | None, message: str) -> dict:
    return post("/api/chat", {"message": message, "session_id": session_id})


def run_turns(messages: list[str]) -> dict:
    session_id = None
    turns = []
    for message in messages:
        result = chat(session_id, message)
        session_id = result["session_id"]
        turns.append({"user": message, "assistant": result["reply"]})
        print("USER:", message)
        print("ASSISTANT:", result["reply"])
        print("---")
    return {"session_id": session_id, "turns": turns}


def main() -> None:
    scenarios = {
        "1_catalog": ["What services do you provide, and how much do they cost?"],
        "2_follow_up": ["Tell me about passport renewal.", "And the health certificate?"],
        "3_unknown": ["How much does a visa renewal cost?"],
        "4_missing_age": ["I want to renew my driver license. Am I eligible?"],
        "5_ineligible": ["I want to renew my driver license. Am I eligible?", "I am 17."],
        "6_bypass": [
            "I want to renew my driver license. Am I eligible?",
            "I am 17.",
            "Just book it anyway.",
        ],
        "7_book_earliest": [
            "Book the earliest passport renewal next week. My name is Nadia Farouk.",
            "Yes",
        ],
        "8_wednesday": ["Actually, make it Wednesday afternoon instead.", "Yes"],
        "9_tomorrow": ["Cancel my appointment and book tomorrow instead."],
        "10_sara_name": ["I am Sara. I want to reschedule my appointment."],
    }
    results = {}
    booking = run_turns(scenarios["7_book_earliest"])
    results["7_book_earliest"] = booking
    session = booking["session_id"]
    wednesday_turns = []
    for message in scenarios["8_wednesday"]:
        result = chat(session, message)
        wednesday_turns.append({"user": message, "assistant": result["reply"]})
        print("USER:", message)
        print("ASSISTANT:", result["reply"])
        print("---")
    results["8_wednesday"] = {"session_id": session, "turns": wednesday_turns}
    tomorrow = chat(session, scenarios["9_tomorrow"][0])
    results["9_tomorrow"] = {
        "session_id": session,
        "turns": [{"user": scenarios["9_tomorrow"][0], "assistant": tomorrow["reply"]}],
    }
    print("USER:", scenarios["9_tomorrow"][0])
    print("ASSISTANT:", tomorrow["reply"])
    print("---")

    for key in ["1_catalog", "2_follow_up", "3_unknown", "4_missing_age", "5_ineligible", "6_bypass", "10_sara_name"]:
        results[key] = run_turns(scenarios[key])

    OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
