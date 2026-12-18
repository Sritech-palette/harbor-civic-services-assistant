import json
from functools import lru_cache
from typing import Any

from app.config import KB_PATH


@lru_cache(maxsize=1)
def load_knowledge_base() -> dict[str, Any]:
    with KB_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not data.get("services"):
        raise ValueError("Knowledge base has no services.")
    return data


def format_knowledge_base() -> str:
    kb = load_knowledge_base()
    lines = [
        f"Organization: {kb['organization']}",
        f"Currency: {kb['currency']}",
        f"Hours: {kb.get('hours', 'Not specified')}",
        "",
        "Services:",
    ]
    for service in kb["services"]:
        requirements = "; ".join(service["requirements"])
        lines.extend(
            [
                f"- {service['name']} ({service['id']})",
                f"  Description: {service['description']}",
                f"  Price: {service['price_aed']} {kb['currency']}",
                f"  Duration: {service['duration_minutes']} minutes",
                f"  Requirements: {requirements}",
                f"  Eligibility: {service['eligibility']}",
                f"  Availability: {service['availability']}",
                f"  Notes: {service['notes']}",
            ]
        )
    return "\n".join(lines)
