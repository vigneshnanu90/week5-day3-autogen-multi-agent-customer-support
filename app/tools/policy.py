"""Shared policy RAG tool available to every sub-agent."""

from typing import Annotated, Literal

from autogen_core.tools import FunctionTool

from app.schemas.tools import PolicyHit
from app.tools.base import ToolContext, make_tool

PolicyDomain = Literal["returns", "refunds", "exchanges", "cancellation", "delivery", "payments", "promos", "goodwill", "security"]


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def search_policy(
        query: Annotated[str, "Natural-language policy question"],
        domain: Annotated[PolicyDomain | None, "Preferred policy area"],
    ) -> list[PolicyHit]:
        return ctx.backends.policies.search(query[:200], domain, k=3)

    return {
        "search_policy": make_tool(ctx, search_policy, "Search official store policies; returns cited sections. Use before stating any rule, window or timeline.", "policy_store"),
    }
