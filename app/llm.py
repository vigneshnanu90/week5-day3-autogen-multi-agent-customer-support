"""Model client factory. All agents get their client from here so tests can swap in a replay client."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from autogen_core.models import ChatCompletionClient, ModelFamily, ModelInfo
from autogen_ext.models.openai import OpenAIChatCompletionClient

from app.config import Settings

log = logging.getLogger("support.llm")


@dataclass
class ModelClients:
    triage: ChatCompletionClient  # triage + composer (fast, cheap)
    agent: ChatCompletionClient  # tool-using sub-agents (stronger)


def _client(model: str, settings: Settings, reasoning_effort: str | None) -> ChatCompletionClient:
    kwargs: dict = {"model": model}
    if reasoning_effort and model.startswith(("gpt-5", "o")):
        kwargs["reasoning_effort"] = reasoning_effort
    if settings.openai_api_key:
        kwargs["api_key"] = settings.openai_api_key
    elif not os.environ.get("OPENAI_API_KEY"):
        # Start anyway: deterministic paths (handoffs, injection blocks, confirmations) still work,
        # and LLM paths fail closed with a safe reply instead of crashing the service at boot.
        log.warning("OPENAI_API_KEY is not set; LLM-backed turns will return a safe fallback reply.")
        kwargs["api_key"] = "missing"
    if settings.assume_model_capabilities:
        # For model names newer than AutoGen's built-in table.
        kwargs["model_info"] = ModelInfo(
            vision=False,
            function_calling=True,
            json_output=True,
            structured_output=True,
            family=ModelFamily.UNKNOWN,
        )
    return OpenAIChatCompletionClient(**kwargs)


def build_model_clients(settings: Settings) -> ModelClients:
    return ModelClients(
        triage=_client(settings.triage_model, settings, settings.triage_reasoning_effort),
        agent=_client(settings.agent_model, settings, settings.agent_reasoning_effort),
    )
