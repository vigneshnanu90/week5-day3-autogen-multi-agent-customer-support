"""Builds AutoGen AssistantAgents per request (stateless agents; state lives in SessionState/ledger)."""

from __future__ import annotations

from autogen_agentchat.agents import AssistantAgent
from autogen_core.models import ChatCompletionClient

from app.agents.prompts import COMPOSER_PROMPT, PLAYBOOKS, SUBAGENT_PREAMBLE, TRIAGE_PROMPT
from app.agents.registry import AgentSpec, intent_catalog
from app.schemas.agents import ComposedReply, SubAgentResult
from app.schemas.triage import TriageDecision
from app.tools import build_tools
from app.tools.base import ToolContext


def build_subagent(spec: AgentSpec, ctx: ToolContext, client: ChatCompletionClient, max_tool_iterations: int) -> AssistantAgent:
    agent_ctx = ctx.for_agent(spec.id)
    return AssistantAgent(
        name=spec.id,
        description=spec.description,
        model_client=client,
        tools=build_tools(agent_ctx, list(spec.tools)),
        system_message=SUBAGENT_PREAMBLE.format(
            label=spec.label, today=ctx.backends.today().strftime("%a %d %b %Y"), playbook=PLAYBOOKS[spec.id]
        ),
        output_content_type=SubAgentResult,
        reflect_on_tool_use=True,
        max_tool_iterations=max_tool_iterations,
    )


def build_triage_agent(client: ChatCompletionClient) -> AssistantAgent:
    return AssistantAgent(
        name="manager_triage",
        model_client=client,
        system_message=TRIAGE_PROMPT.format(intent_catalog=intent_catalog()),
        output_content_type=TriageDecision,
    )


def build_composer_agent(client: ChatCompletionClient, feedback: str = "") -> AssistantAgent:
    return AssistantAgent(
        name="manager_composer",
        model_client=client,
        system_message=COMPOSER_PROMPT.format(feedback=feedback),
        output_content_type=ComposedReply,
    )
