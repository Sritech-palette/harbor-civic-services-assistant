import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent import reply, reset_session
from app.config import STATIC_DIR, active_model, active_provider
from app.kb import load_knowledge_base
from app.llm import LLMCallError, LLMConfigError, is_configured
from app.scheduling import init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    logger.info("Appointment database is ready.")
    yield


app = FastAPI(title="Harbor Civic Services Assistant", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    reply: str


class ResetRequest(BaseModel):
    session_id: str


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, object]:
    kb = load_knowledge_base()
    return {
        "status": "ok",
        "organization": kb["organization"],
        "service_count": len(kb["services"]),
        "llm_configured": is_configured(),
        "llm_provider": active_provider(),
        "llm_model": active_model(),
    }


@app.get("/api/services")
def services() -> dict[str, object]:
    return load_knowledge_base()


@app.post("/api/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    session_id = payload.session_id or str(uuid4())
    try:
        assistant_reply = reply(session_id, message)
    except LLMConfigError as exc:
        logger.error("Chat blocked: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMCallError as exc:
        logger.error("Chat failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected chat error")
        raise HTTPException(status_code=500, detail="The assistant hit an unexpected error.") from exc

    return ChatResponse(session_id=session_id, reply=assistant_reply)


@app.post("/api/reset")
def reset(payload: ResetRequest) -> dict[str, str]:
    reset_session(payload.session_id)
    return {"status": "reset"}
