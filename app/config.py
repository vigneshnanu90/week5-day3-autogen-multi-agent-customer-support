"""Runtime configuration (env vars prefixed with SUPPORT_, plus OPENAI_API_KEY)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SUPPORT_", env_file=".env", extra="ignore")

    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    triage_model: str = "gpt-5-mini"
    agent_model: str = "gpt-5-mini"
    # Reasoning models spend most of a turn "thinking"; support routing and tool lookups need little of it.
    triage_reasoning_effort: str | None = "low"
    agent_reasoning_effort: str | None = "low"
    assume_model_capabilities: bool = False

    db_path: str = ":memory:"

    high_value_order_inr: float = 25_000
    vip_ltv_inr: float = 200_000
    repeat_unresolved_limit: int = 3
    max_agents_per_turn: int = 3
    agent_timeout_s: float = 45
    max_tool_iterations: int = 4
    goodwill_max_inr: float = 500
    max_reply_chars: int = 1200
    history_turns_for_context: int = 6

    allowed_origins: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
