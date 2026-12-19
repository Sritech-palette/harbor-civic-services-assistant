import json
import logging
import ssl
import time
import urllib.error
import urllib.request
from typing import Any

from app.config import CURSOR_API_KEY, CURSOR_MODEL

logger = logging.getLogger(__name__)

API_BASE = "https://api.cursor.com/v1"
POLL_SECONDS = 2
MAX_WAIT_SECONDS = 120
TERMINAL_STATUSES = {"FINISHED", "ERROR", "CANCELLED", "EXPIRED"}


class CursorAPIError(RuntimeError):
    """Raised when the Cursor Cloud Agents API call fails."""


def _request(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{API_BASE}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {CURSOR_API_KEY}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60, context=ssl.create_default_context()) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        logger.error("Cursor API %s %s failed: %s %s", method, path, exc.code, detail[:500])
        raise CursorAPIError(f"Cursor API request failed with status {exc.code}.") from exc
    except urllib.error.URLError as exc:
        logger.exception("Cursor API connection failed")
        raise CursorAPIError("Could not reach the Cursor API.") from exc


def _wait_for_run(agent_id: str, run_id: str) -> str:
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    while time.monotonic() < deadline:
        run = _request("GET", f"/agents/{agent_id}/runs/{run_id}")
        status = str(run.get("status") or "")
        if status in TERMINAL_STATUSES:
            if status != "FINISHED":
                raise CursorAPIError(f"Cursor run ended with status {status}.")
            result = str(run.get("result") or "").strip()
            if not result:
                raise CursorAPIError("Cursor returned an empty response.")
            return result
        time.sleep(POLL_SECONDS)
    raise CursorAPIError("Cursor timed out while generating a reply.")


def create_agent(prompt: str) -> tuple[str, str]:
    started = time.perf_counter()
    try:
        created = _request(
            "POST",
            "/agents",
            {
                "prompt": {"text": prompt},
                "model": {"id": CURSOR_MODEL},
            },
        )
        agent = created.get("agent") or {}
        run = created.get("run") or {}
        agent_id = agent.get("id")
        run_id = run.get("id") or agent.get("latestRunId")
        if not agent_id or not run_id:
            raise CursorAPIError("Cursor did not return an agent run.")
        result = _wait_for_run(str(agent_id), str(run_id))
        return str(agent_id), result
    finally:
        logger.info("Cursor create_agent finished in %.2fs", time.perf_counter() - started)


def follow_up(agent_id: str, prompt: str) -> str:
    started = time.perf_counter()
    try:
        created = None
        for attempt in range(6):
            try:
                created = _request(
                    "POST",
                    f"/agents/{agent_id}/runs",
                    {"prompt": {"text": prompt}},
                )
                break
            except CursorAPIError as exc:
                if "409" not in str(exc) or attempt == 5:
                    raise
                logger.info("Cursor agent %s is busy; retrying follow-up", agent_id)
                time.sleep(2)
        if created is None:
            raise CursorAPIError("Cursor did not accept the follow-up.")
        run = created.get("run") or created
        run_id = run.get("id")
        if not run_id:
            raise CursorAPIError("Cursor did not return a follow-up run.")
        return _wait_for_run(agent_id, str(run_id))
    finally:
        logger.info("Cursor follow_up finished in %.2fs", time.perf_counter() - started)
