"""Tool plumbing shared by every domain module.

* ToolContext binds the authenticated customer, session and backends: the LLM never supplies
  customer_id, so it cannot read or act on someone else's data.
* make_tool() wraps a plain async function into an AutoGen FunctionTool that:
  - returns a uniform Envelope (ok/data/error_code/source/fetched_at) as JSON to the model,
  - records every call into the per-turn FactLedger (provenance for the grounding check),
  - converts exceptions into a safe UPSTREAM_UNAVAILABLE error (no stack traces to the model).
* Write operations are *staged* (stage_action) and only run after the customer clicks Confirm.

NOTE for tool modules: do not use `from __future__ import annotations`; AutoGen resolves the
annotations of the wrapped function against this module's globals, so they must be real types.
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable

from autogen_core.tools import FunctionTool
from pydantic import BaseModel

from app.config import Settings
from app.data.interfaces import Backends
from app.schemas.agents import ToolFact
from app.schemas.tools import ActionResult, ErrorCode, OrderSummary
from app.session import SessionState

log = logging.getLogger("support.tools")


class ToolError(Exception):
    def __init__(self, code: ErrorCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class FactLedger:
    facts: list[ToolFact] = field(default_factory=list)

    def record(self, agent: str, tool: str, args: dict[str, Any], ok: bool, data: Any, source: str) -> ToolFact:
        fact = ToolFact(
            fact_id=f"F{len(self.facts) + 1}", tool=tool, agent=agent, args=args, ok=ok, data=data,
            source=source, fetched_at=datetime.now(),
        )
        self.facts.append(fact)
        return fact

    def for_agent(self, agent: str) -> list[ToolFact]:
        return [f for f in self.facts if f.agent == agent]

    def find(self, tool: str, ok: bool = True) -> list[ToolFact]:
        return [f for f in self.facts if f.tool == tool and f.ok == ok]


@dataclass
class ToolContext:
    customer_id: str
    session: SessionState
    backends: Backends
    settings: Settings
    ledger: FactLedger
    agent_id: str = "manager"

    def for_agent(self, agent_id: str) -> "ToolContext":
        return ToolContext(self.customer_id, self.session, self.backends, self.settings, self.ledger, agent_id)

    # -------------------------------------------------------------- helpers for tool bodies
    async def require_order(self, order_id: str) -> OrderSummary:
        order = await self.backends.orders.get_order(self.customer_id, norm_order_id(order_id))
        if order is None:
            # Same answer for "doesn't exist" and "belongs to someone else": no existence leak.
            raise ToolError(ErrorCode.NOT_FOUND, f"No order {order_id} found on this account.")
        return order

    def stage_action(self, kind: str, params: dict[str, Any], summary: str) -> ActionResult:
        pa = self.session.stage(kind, params, summary, self.agent_id)
        return ActionResult(
            action=kind, status="pending_confirmation", pending_action_id=pa.pending_action_id,
            message=f"Staged, NOT yet done: {summary}. Ask the customer to tap Confirm to proceed.",
        )


def norm_order_id(order_id: str) -> str:
    o = (order_id or "").strip().upper().replace(" ", "")
    if o.isdigit():
        o = f"ORD-{o}"
    if o.startswith("ORD") and not o.startswith("ORD-"):
        o = "ORD-" + o[3:]
    return o


def _to_jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_to_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in value.items()}
    return value


def make_tool(ctx: ToolContext, fn: Callable[..., Awaitable[Any]], description: str, source: str) -> FunctionTool:
    name = fn.__name__
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> str:
        bound = sig.bind_partial(*args, **kwargs)
        call_args = {k: v for k, v in bound.arguments.items()}
        now = datetime.now()
        try:
            data = _to_jsonable(await fn(*args, **kwargs))
            ctx.ledger.record(ctx.agent_id, name, call_args, True, data, source)
            env = {"ok": True, "data": data, "source": source, "fetched_at": now.isoformat(timespec="seconds")}
        except ToolError as e:
            ctx.ledger.record(ctx.agent_id, name, call_args, False, {"error_code": e.code.value}, source)
            env = {"ok": False, "error_code": e.code.value, "error_message": e.message, "source": source,
                   "fetched_at": now.isoformat(timespec="seconds")}
        except Exception:  # noqa: BLE001 - never leak internals to the model
            log.exception("tool %s failed", name)
            ctx.ledger.record(ctx.agent_id, name, call_args, False, {"error_code": "upstream_unavailable"}, source)
            env = {"ok": False, "error_code": ErrorCode.UPSTREAM_UNAVAILABLE.value,
                   "error_message": "This system is temporarily unavailable.", "source": source,
                   "fetched_at": now.isoformat(timespec="seconds")}
        return json.dumps(env, default=str)

    wrapper.__signature__ = sig.replace(return_annotation=str)  # type: ignore[attr-defined]
    wrapper.__annotations__ = {**getattr(fn, "__annotations__", {}), "return": str}
    # strict=True: OpenAI structured-output mode (used by every sub-agent) only accepts strict tools,
    # which also means no default argument values: optional inputs are nullable but required.
    return FunctionTool(wrapper, description=description, name=name, strict=True)


def new_ref(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"
