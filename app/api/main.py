"""FastAPI service consumed by the Next.js frontend.

POST /chat        -> ChatResponse (reply, active_agent, avatar_mood, suggested_actions, escalated, handoff ...)
POST /chat/stream -> Server-Sent Events: routed, agent_start, agent_done, handoff, composing, then final {response}
GET  /health   -> liveness
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app.config import get_settings
from app.data.backends import build_mock_backends
from app.llm import build_model_clients
from app.orchestrator import TURN_EVENTS, Orchestrator
from app.schemas.api import ChatRequest, ChatResponse
from app.session import InMemorySessionStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("support.api")

_CUSTOMER_ID = re.compile(r"^CUST-\d{3,10}$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    backends, store = await build_mock_backends(settings)
    app.state.orchestrator = Orchestrator(settings, backends, build_model_clients(settings), InMemorySessionStore())
    yield
    await store.close()


app = FastAPI(title="AutoGen Customer Support", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().allowed_origins.split(",") if o.strip()],
    allow_methods=["POST", "GET"],
    allow_headers=["Content-Type", "Authorization", "X-Customer-Id"],
)


async def current_customer(x_customer_id: str | None = Header(default=None)) -> str:
    """AUTH STUB. In production, verify the session JWT (e.g. from NextAuth) and read the customer id
    from its claims; never trust a client-supplied id. The id bound here is what every tool is scoped to."""
    if not x_customer_id or not _CUSTOMER_ID.match(x_customer_id):
        raise HTTPException(status_code=401, detail="Not signed in")
    return x_customer_id


def get_orchestrator(request: Request) -> Orchestrator:
    return request.app.state.orchestrator


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, customer_id: str = Depends(current_customer),
               orch: Orchestrator = Depends(get_orchestrator)) -> ChatResponse:
    if not req.message.strip() and req.action is None:
        raise HTTPException(status_code=422, detail="message or action is required")
    return await orch.handle(customer_id, req)


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest, customer_id: str = Depends(current_customer),
                      orch: Orchestrator = Depends(get_orchestrator)) -> StreamingResponse:
    """Same turn as /chat, but streams progress so the UI can show routing as soon as triage decides."""
    if not req.message.strip() and req.action is None:
        raise HTTPException(status_code=422, detail="message or action is required")
    queue: asyncio.Queue = asyncio.Queue()

    async def run() -> None:
        TURN_EVENTS.set(queue)  # this task's own context: only this turn's events land in the queue
        try:
            resp = await orch.handle(customer_id, req)
            queue.put_nowait({"type": "final", "response": resp.model_dump(mode="json")})
        except Exception:  # noqa: BLE001
            log.exception("stream turn failed")
            queue.put_nowait({"type": "error", "detail": "Something went wrong. Please try again."})
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())

    async def events():
        try:
            while (ev := await queue.get()) is not None:
                yield "data: " + json.dumps(ev) + "\n\n"
        finally:
            await asyncio.shield(task)  # a closed tab must not cut a turn off half-way (session lock, staged actions)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong. Please try again."})
