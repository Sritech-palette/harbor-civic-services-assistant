import logging

from openai import APIError, APITimeoutError, OpenAI

from app.config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    LLM_TIMEOUT_SECONDS,
    active_provider,
)
from app.cursor_api import CursorAPIError, create_agent, follow_up

logger = logging.getLogger(__name__)


class LLMConfigError(RuntimeError):
    """Raised when the model cannot be called because configuration is missing."""


class LLMCallError(RuntimeError):
    """Raised when the model request fails."""


def is_configured() -> bool:
    return active_provider() != "none"


def complete(messages: list[dict[str, str]]) -> str:
    if active_provider() != "openai_compatible":
        raise LLMConfigError("OpenAI-compatible completion is not the active provider.")
    return _complete_openai(messages)


def complete_cursor(prompt: str, agent_id: str | None = None) -> tuple[str, str]:
    if active_provider() != "cursor":
        raise LLMConfigError("Cursor is not the active provider.")
    try:
        if agent_id:
            return agent_id, follow_up(agent_id, prompt)
        return create_agent(prompt)
    except CursorAPIError as exc:
        raise LLMCallError(str(exc)) from exc


def _complete_openai(messages: list[dict[str, str]]) -> str:
    client = OpenAI(
        api_key=LLM_API_KEY,
        base_url=LLM_BASE_URL,
        timeout=LLM_TIMEOUT_SECONDS,
    )
    try:
        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
            temperature=0.2,
        )
    except APITimeoutError as exc:
        logger.exception("LLM request timed out")
        raise LLMCallError("The language model timed out. Please try again.") from exc
    except APIError as exc:
        logger.exception("LLM request failed")
        raise LLMCallError("The language model request failed. Please try again.") from exc
    except Exception as exc:
        logger.exception("Unexpected LLM error")
        raise LLMCallError("The assistant could not reach the language model.") from exc

    content = (response.choices[0].message.content or "").strip()
    if not content:
        raise LLMCallError("The language model returned an empty response.")
    return content
