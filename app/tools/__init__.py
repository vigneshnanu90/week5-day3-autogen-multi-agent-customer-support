"""Tool catalog: builds context-bound tools and hands each agent only its allow-listed subset."""

from __future__ import annotations

from autogen_core.tools import FunctionTool

from app.tools import (
    account,
    billing,
    cancellation,
    catalog,
    delivery,
    escalation,
    exchange,
    policy,
    promo,
    refunds,
    tracking,
)
from app.tools.base import ToolContext

_BUILDERS = (tracking, delivery, refunds, escalation, cancellation, exchange, billing, catalog, promo, account, policy)


def build_tools(ctx: ToolContext, names: list[str]) -> list[FunctionTool]:
    catalog_map: dict[str, FunctionTool] = {}
    for mod in _BUILDERS:
        catalog_map.update(mod.build(ctx))
    missing = [n for n in names if n not in catalog_map]
    if missing:
        raise KeyError(f"unknown tools in registry: {missing}")
    return [catalog_map[n] for n in names]


def all_tool_names(ctx: ToolContext) -> set[str]:
    names: set[str] = set()
    for mod in _BUILDERS:
        names.update(mod.build(ctx).keys())
    return names
