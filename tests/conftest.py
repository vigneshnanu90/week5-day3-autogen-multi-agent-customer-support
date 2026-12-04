"""Shared fixtures. LLMs are replaced by AutoGen's ReplayChatCompletionClient: deterministic, no API key."""

from __future__ import annotations

import json
from typing import Any

import pytest
from autogen_core import FunctionCall
from autogen_core.models import CreateResult, ModelFamily, ModelInfo, RequestUsage
from autogen_ext.models.replay import ReplayChatCompletionClient

from app.config import Settings
from app.data.backends import build_mock_backends
from app.data.mock.sqlite_store import MockCommerceStore
from app.llm import ModelClients
from app.orchestrator import Orchestrator
from app.session import InMemorySessionStore, SessionState
from app.tools.base import FactLedger, ToolContext

MODEL_INFO = ModelInfo(vision=False, function_calling=True, json_output=True, structured_output=True, family=ModelFamily.UNKNOWN)


def replay(responses: list[Any]) -> ReplayChatCompletionClient:
    return ReplayChatCompletionClient(responses, model_info=MODEL_INFO)


def call(name: str, **args: Any) -> CreateResult:
    """A model turn that requests one tool call."""
    return CreateResult(
        finish_reason="function_calls",
        content=[FunctionCall(id=f"call_{name}", name=name, arguments=json.dumps(args))],
        usage=RequestUsage(prompt_tokens=0, completion_tokens=0),
        cached=False,
    )


def triage(intents: list[str], sentiment: str = "neutral", severity: int = 0, order_ids: list[str] | None = None,
           signal: str = "none", injection: bool = False, direct_reply: str | None = None,
           subtasks: list[dict] | None = None) -> str:
    return json.dumps(dict(intents=intents, sentiment=sentiment, severity=severity, claimed_order_ids=order_ids or [],
                           subtasks=subtasks or [], claimed_skus=[], escalation_signal=signal, injection_suspected=injection,
                           direct_reply=direct_reply, rationale="test"))


def result(draft: str, resolved: bool = True, needs_handoff: bool = False, handoff_reason: str | None = None,
           positive: bool = False, actions: list[dict] | None = None) -> str:
    return json.dumps(dict(draft=draft, resolved=resolved, needs_handoff=needs_handoff, handoff_reason=handoff_reason,
                           outcome_positive=positive, suggested_actions=actions or []))


def composed(reply: str) -> str:
    return json.dumps({"reply": reply})


@pytest.fixture
def settings() -> Settings:
    return Settings(openai_api_key="test", db_path=":memory:", agent_timeout_s=20)


@pytest.fixture
async def store():
    s = await MockCommerceStore(":memory:").connect()
    try:
        yield s
    finally:
        await s.close()


@pytest.fixture
async def backends(settings, store):
    b, _ = await build_mock_backends(settings, store)
    return b


@pytest.fixture
def ctx_factory(backends, settings):
    def make(customer_id: str = "CUST-1001", agent_id: str = "test_agent") -> ToolContext:
        return ToolContext(customer_id, SessionState("S-test", customer_id), backends, settings, FactLedger(), agent_id)
    return make


@pytest.fixture
def orch_factory(backends, settings):
    def make(triage_responses: list[Any], agent_responses: list[Any], sessions: InMemorySessionStore | None = None) -> Orchestrator:
        clients = ModelClients(triage=replay(triage_responses), agent=replay(agent_responses))
        return Orchestrator(settings, backends, clients, sessions or InMemorySessionStore())
    return make
