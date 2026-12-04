"""Manager orchestration pipeline.

  1 pre-guard (normalise + injection scan)      5 compose (merge drafts into one reply)
  2 hard escalation rules (no LLM)              6 post-guard (output filter + grounding, 1 regeneration)
  3 triage (Manager agent, structured)          7 payload (agent badge, avatar mood, actions, handoff)
  4 sequential dispatch to sub-agents (tools, structured results, earlier results passed forward)

Staged write actions are executed only from an explicit Confirm click (see app/tools/actions.py).
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import uuid
from dataclasses import dataclass, field

from autogen_agentchat.base import TaskResult
from autogen_agentchat.messages import StructuredMessage
from autogen_core import CancellationToken

from app.agents.factory import build_composer_agent, build_subagent, build_triage_agent
from app.agents.registry import AGENTS, HUMAN_BADGE, MANAGER_BADGE, AgentSpec, by_id
from app.config import Settings
from app.data.interfaces import Backends
from app.guardrails import escalation_rules, grounding, injection, output_filter
from app.guardrails.escalation_rules import EscalationDecision
from app.llm import ModelClients
from app.schemas.agents import ComposedReply, SubAgentResult, SubAgentRun
from app.schemas.api import ActionType, ActiveAgent, AvatarMood, ChatRequest, ChatResponse, HandoffInfo, SuggestedAction
from app.schemas.handoff import HandoffReason, HandoffTicket
from app.schemas.triage import AGENT_INTENTS, Intent, Sentiment, TriageDecision
from app.session import SessionState, SessionStore, Turn
from app.tools import actions
from app.tools.actions import CONFIRM_LABELS
from app.tools.base import FactLedger, ToolContext, norm_order_id

log = logging.getLogger("support.orchestrator")

SAFE_ERROR_REPLY = ("Sorry, I'm having trouble looking that up right now. Please try again in a moment, "
                    "or I can connect you with a member of our support team.")
BLOCKED_REPLY = ("I can only help with your orders, deliveries, returns and refunds, payments, products, offers and your account. "
                 "What can I help you with today?")
GROUNDING_FALLBACK = ("I want to be sure I give you accurate details, so I've asked a member of our support team to "
                      "double-check this for you.")

HANDOFF_TEMPLATES: dict[HandoffReason, str] = {
    HandoffReason.THREAT: "I've passed this conversation to our senior support team (ticket {ticket}). They will review it and contact you.",
    HandoffReason.SAFETY: ("I'm really sorry. Your safety comes first. Please stop using the product, unplug it if it is electrical, and keep it away "
                           "from anything flammable. I've raised an urgent case (ticket {ticket}) and a specialist will contact you within about {eta} minutes."),
    HandoffReason.LEGAL: ("I understand this is serious. I've escalated your case to our specialist team (ticket {ticket}), "
                          "and they will contact you within about {eta} minutes."),
    HandoffReason.CHARGEBACK: ("Thanks for letting us know. Bank disputes are handled by our payments disputes team. I've passed your case to them "
                               "(ticket {ticket}) and they will contact you within about {eta} minutes."),
    HandoffReason.REPEAT_UNRESOLVED: ("I'm sorry this still isn't sorted. That's not the experience we want for you. I've escalated it to a senior "
                                      "specialist (ticket {ticket}), who will contact you within about {eta} minutes and stay with it until it's resolved."),
    HandoffReason.CUSTOMER_REQUESTED: ("Of course. I'm connecting you with a member of our support team (ticket {ticket}). "
                                       "They'll be with you within about {eta} minutes."),
    HandoffReason.VIP_HIGH_VALUE: ("I'm very sorry about this. I've escalated your case to our senior support team (ticket {ticket}), "
                                   "who will contact you within about {eta} minutes."),
}
DEFAULT_HANDOFF = "I've passed this to a member of our support team (ticket {ticket}), who will contact you within about {eta} minutes."

ACTION_TO_MESSAGE: dict[ActionType, str] = {
    ActionType.TRACK_ORDER: "Where is my order {order_id}?",
    ActionType.VIEW_ORDER: "Show me the details of order {order_id}.",
    ActionType.START_RETURN: "I want to return an item from order {order_id}.",
    ActionType.VIEW_PRODUCT: "Tell me about product {sku}.",
    ActionType.APPLY_COUPON: "Can I use coupon {code}?",
    ActionType.RESET_PASSWORD: "How do I reset my password?",
}


@dataclass
class TurnState:
    session: SessionState
    turn_id: str
    message: str
    ledger: FactLedger = field(default_factory=FactLedger)
    triage: TriageDecision | None = None
    runs: list[SubAgentRun] = field(default_factory=list)
    ticket: HandoffTicket | None = None
    escalation: EscalationDecision | None = None
    pending_before: set[str] = field(default_factory=set)
    flags: list[str] = field(default_factory=list)
    tokens: int = 0


# Progress events for POST /chat/stream. The API sets a queue for the running turn; emit() is a no-op otherwise.
TURN_EVENTS: contextvars.ContextVar[asyncio.Queue | None] = contextvars.ContextVar("turn_events", default=None)


def emit(kind: str, **data) -> None:
    q = TURN_EVENTS.get()
    if q is not None:
        q.put_nowait({"type": kind, **data})


class Orchestrator:
    def __init__(self, settings: Settings, backends: Backends, clients: ModelClients, sessions: SessionStore):
        self.settings = settings
        self.backends = backends
        self.clients = clients
        self.sessions = sessions

    # ================================================================== entry point
    async def handle(self, customer_id: str, req: ChatRequest) -> ChatResponse:
        session = await self.sessions.get_or_create(req.session_id, customer_id)
        async with session.lock:  # one turn at a time per session
            turn_id = f"T-{uuid.uuid4().hex[:12]}"
            try:
                resp, customer_text = await self._route_request(session, req, turn_id)
            except Exception:  # noqa: BLE001
                log.exception("turn %s failed", turn_id)
                resp = self._response(session, turn_id, SAFE_ERROR_REPLY, MANAGER_BADGE, AvatarMood.APOLOGETIC,
                                      [SuggestedAction(label="Talk to a person", action=ActionType.TALK_TO_HUMAN)])
                customer_text = req.message
            session.history.append(Turn("customer", output_filter.redact_pii(customer_text or "")))
            session.history.append(Turn("assistant", resp.reply, resp.active_agent.id))
            return resp

    async def _route_request(self, session: SessionState, req: ChatRequest, turn_id: str) -> tuple[ChatResponse, str]:
        if req.action is not None:
            a = req.action
            if a.action is ActionType.CONFIRM:
                return await self._confirm(session, turn_id, str(a.payload.get("pending_action_id", ""))), f"[clicked: {a.label}]"
            if a.action is ActionType.DECLINE:
                session.pending_actions.pop(str(a.payload.get("pending_action_id", "")), None)
                return self._response(session, turn_id, "No problem, I haven't made any changes. Is there anything else I can help with?",
                                      MANAGER_BADGE, AvatarMood.NEUTRAL), f"[clicked: {a.label}]"
            if a.action is ActionType.TALK_TO_HUMAN:
                ts = TurnState(session, turn_id, "Customer asked to talk to a person.")
                return await self._deterministic_handoff(
                    ts, EscalationDecision(HandoffReason.CUSTOMER_REQUESTED, "talk_to_human button")), "[clicked: Talk to a person]"
            if a.action is ActionType.QUICK_REPLY:
                text = str(a.payload.get("text", ""))[:500]
            elif a.action in ACTION_TO_MESSAGE:
                try:
                    text = ACTION_TO_MESSAGE[a.action].format(**{k: str(v)[:40] for k, v in a.payload.items()})
                except KeyError:
                    text = a.label
            else:
                text = a.label
            return await self._handle_message(session, turn_id, text), text
        return await self._handle_message(session, turn_id, req.message), req.message

    # ================================================================== confirm / decline
    async def _confirm(self, session: SessionState, turn_id: str, pending_id: str) -> ChatResponse:
        pa = session.pop_pending(pending_id)
        if pa is None:
            return self._response(session, turn_id, "That request has expired or was already handled. Tell me what you'd like to do and I'll set it up again.",
                                  MANAGER_BADGE, AvatarMood.NEUTRAL)
        result = await actions.execute(self.backends, session.customer_id, pa)
        spec = by_id(pa.agent_id)
        badge = (spec.id, spec.label) if spec else MANAGER_BADGE
        reply = output_filter.clean_reply(result.reply, self.settings.max_reply_chars).text
        log.info("confirmed action kind=%s ok=%s session=%s", pa.kind, result.ok, session.session_id)
        return self._response(session, turn_id, reply, badge, result.mood, result.suggested_actions, contributing=[badge[0]])

    # ================================================================== main pipeline
    async def _handle_message(self, session: SessionState, turn_id: str, raw_message: str) -> ChatResponse:
        message = injection.normalize(raw_message)[:4000]
        if not message:
            return self._response(session, turn_id, "How can I help you today?", MANAGER_BADGE, AvatarMood.NEUTRAL)
        ts = TurnState(session, turn_id, message, pending_before=set(session.pending_actions))

        # 1. pre-guard
        scan = injection.scan(message)
        if scan.level is injection.InjectionLevel.BLOCKED:
            log.warning("injection blocked session=%s labels=%s", session.session_id, scan.labels)
            return self._response(session, turn_id, BLOCKED_REPLY, MANAGER_BADGE, AvatarMood.NEUTRAL, self._starter_actions())
        if scan.level is injection.InjectionLevel.SUSPECTED:
            ts.flags.append(f"injection_suspected:{','.join(scan.labels)}")

        # 2. hard escalation rules (no LLM can veto these)
        history = await self.backends.accounts.complaint_history(session.customer_id)
        pre = escalation_rules.pre_triage(message, history.open_complaints, self.settings.repeat_unresolved_limit)
        if pre:
            return await self._deterministic_handoff(ts, pre)

        # 3. triage
        ts.triage = await self._triage(ts)
        if ts.triage is None:
            return self._response(session, turn_id, SAFE_ERROR_REPLY, MANAGER_BADGE, AvatarMood.APOLOGETIC,
                                  [SuggestedAction(label="Talk to a person", action=ActionType.TALK_TO_HUMAN)])
        if ts.triage.injection_suspected:
            ts.flags.append("triage_injection_suspected")

        max_value = await self._max_claimed_order_value(session.customer_id, ts.triage.claimed_order_ids)
        post = escalation_rules.post_triage(
            ts.triage, is_vip=history.is_vip, max_claimed_order_value=max_value,
            high_value_threshold=self.settings.high_value_order_inr, unresolved_turns=session.unresolved_turns,
            repeat_limit=self.settings.repeat_unresolved_limit,
        )
        if post and post.reason in (HandoffReason.THREAT, HandoffReason.SAFETY, HandoffReason.LEGAL, HandoffReason.CHARGEBACK):
            return await self._deterministic_handoff(ts, post)
        ts.escalation = post

        specs = self._select_specs(ts.triage, forced_escalation=post is not None)
        emit("routed", agents=[{"id": s.id, "label": s.label} for s in specs], escalating=post is not None)
        if not specs:
            return self._direct_reply(ts)

        # 4. dispatch
        for spec in specs:
            emit("agent_start", agent=spec.id)
            run = await self._run_subagent(spec, ts)
            ts.runs.append(run)
            emit("agent_done", agent=spec.id, ok=run.result is not None)

        # handoff bookkeeping (agent-created ticket, or one we must create)
        await self._ensure_handoff(ts)

        # 5 + 6. compose and verify
        emit("composing")
        reply = await self._compose_and_verify(ts)

        # 7. payload
        return self._finalize(ts, reply)

    # ================================================================== stages
    async def _triage(self, ts: TurnState) -> TriageDecision | None:
        agent = build_triage_agent(self.clients.triage)
        task = (
            f"Recent conversation:\n{injection.wrap_untrusted(ts.session.recent_transcript(self.settings.history_turns_for_context), 'transcript')}\n\n"
            f"Latest customer message:\n{injection.wrap_untrusted(ts.message)}"
        )
        if ts.flags:
            task += "\n\nNote: an automated scan flagged possible instruction-injection in the latest message."
        try:
            result = await asyncio.wait_for(agent.run(task=task), timeout=self.settings.agent_timeout_s)
        except Exception:  # noqa: BLE001
            log.exception("triage failed")
            return None
        ts.tokens += _tokens(result)
        msg = result.messages[-1]
        if isinstance(msg, StructuredMessage) and isinstance(msg.content, TriageDecision):
            return msg.content
        log.error("triage returned %s", type(msg).__name__)
        return None

    def _select_specs(self, triage: TriageDecision, forced_escalation: bool) -> list[AgentSpec]:
        intents: list[Intent] = []
        if forced_escalation:
            intents.append(Intent.NEGATIVE_REVIEW_ESCALATION)
        for i in triage.intents:
            if i in AGENT_INTENTS and i not in intents:
                intents.append(i)
        if triage.severity >= 2 and Intent.NEGATIVE_REVIEW_ESCALATION in intents:
            intents.remove(Intent.NEGATIVE_REVIEW_ESCALATION)
            intents.insert(0, Intent.NEGATIVE_REVIEW_ESCALATION)
        return [AGENTS[i] for i in intents[: self.settings.max_agents_per_turn]]

    def _direct_reply(self, ts: TurnState) -> ChatResponse:
        assert ts.triage is not None
        text = ts.triage.direct_reply or BLOCKED_REPLY
        cleaned = output_filter.clean_reply(text, 400).text
        corpus = grounding.build_corpus([], [ts.message], self.backends.today())
        if not cleaned or not grounding.check_reply(cleaned, corpus).ok:
            cleaned = BLOCKED_REPLY
        mood = AvatarMood.HAPPY if ts.triage.intents == [Intent.SMALL_TALK] else AvatarMood.NEUTRAL
        return self._response(ts.session, ts.turn_id, cleaned, MANAGER_BADGE, mood, self._starter_actions())

    async def _run_subagent(self, spec: AgentSpec, ts: TurnState) -> SubAgentRun:
        assert ts.triage is not None
        ctx = ToolContext(ts.session.customer_id, ts.session, self.backends, self.settings, ts.ledger)
        agent = build_subagent(spec, ctx, self.clients.agent, self.settings.max_tool_iterations)
        task = self._subagent_task(spec, ts)
        token = CancellationToken()
        before = len(ts.ledger.facts)
        try:
            result = await asyncio.wait_for(agent.run(task=task, cancellation_token=token), timeout=self.settings.agent_timeout_s)
        except asyncio.TimeoutError:
            token.cancel()
            log.error("agent %s timed out", spec.id)
            return SubAgentRun(agent_id=spec.id, label=spec.label, result=None, error="timeout")
        except Exception as e:  # noqa: BLE001
            log.exception("agent %s failed", spec.id)
            return SubAgentRun(agent_id=spec.id, label=spec.label, result=None, error=type(e).__name__)
        ts.tokens += _tokens(result)
        fact_ids = [f.fact_id for f in ts.ledger.facts[before:]]
        msg = result.messages[-1]
        if isinstance(msg, StructuredMessage) and isinstance(msg.content, SubAgentResult):
            return SubAgentRun(agent_id=spec.id, label=spec.label, result=msg.content, fact_ids=fact_ids)
        return SubAgentRun(agent_id=spec.id, label=spec.label, result=None, error=f"unexpected {type(msg).__name__}", fact_ids=fact_ids)

    def _subagent_task(self, spec: AgentSpec, ts: TurnState) -> str:
        assert ts.triage is not None
        parts = [
            f"Recent conversation:\n{injection.wrap_untrusted(ts.session.recent_transcript(self.settings.history_turns_for_context), 'transcript')}",
            f"Latest customer message:\n{injection.wrap_untrusted(ts.message)}",
            f"Customer sentiment: {ts.triage.sentiment.value} (severity {ts.triage.severity}).",
        ]
        sub = next((t for t in ts.triage.subtasks if t.intent is spec.intent), None)
        if sub:
            # The manager's split of the message: keeps multi-intent requests from mixing up orders.
            target = (f"the order the customer named for this: {sub.order_id} (verify it)" if sub.order_id else
                      "no order ID was given for this part; identify the right order with list_recent_orders"
                      + (f" by matching '{sub.item_hint}'" if sub.item_hint else "") + ", or ask")
            parts.append("YOUR PART (from the manager):\n" + injection.wrap_untrusted(sub.ask, "manager_subtask")
                         + f"\nTarget: {target}. Other order IDs in the message belong to other specialists; ignore them.")
        elif ts.triage.claimed_order_ids:
            parts.append("Order IDs the customer typed (unverified; they may belong to a different part of the message, so use only "
                         "the one matching what YOU handle, otherwise find the right order with list_recent_orders): "
                         + ", ".join(ts.triage.claimed_order_ids[:5]))
        if ts.triage.claimed_skus:
            parts.append(f"SKUs the customer typed (unverified): {', '.join(ts.triage.claimed_skus[:5])}")
        prior = [r for r in ts.runs if r.result]
        if prior:
            notes = "\n".join(f"[{r.label}] {r.result.draft}" for r in prior)  # type: ignore[union-attr]
            parts.append("Other specialists already answered these parts (do not repeat them; build on them):\n"
                         + injection.wrap_untrusted(notes, "specialist_notes"))
        if ts.session.pending_actions:
            parts.append("Actions already waiting for the customer's confirmation: "
                         + "; ".join(p.summary for p in ts.session.pending_actions.values()))
        if ts.escalation and spec.intent is Intent.NEGATIVE_REVIEW_ESCALATION:
            parts.append(f"MANDATORY: a human handoff is required ({ts.escalation.reason.value}). Call create_handoff_ticket with "
                         f"reason '{ts.escalation.reason.value}', acknowledge the customer warmly, and tell them the ticket number and ETA.")
            if ts.session.handoff_ticket_id:
                parts[-1] = (f"The customer already has an open human-handoff case ({ts.session.handoff_ticket_id}). Do NOT create another ticket; "
                             "reassure them it is with the specialist team.")
        parts.append(f"Handle ONLY the {spec.label} part of this message.")
        return "\n\n".join(parts)

    async def _ensure_handoff(self, ts: TurnState) -> None:
        for f in ts.ledger.find("create_handoff_ticket"):
            ts.ticket = HandoffTicket.model_validate(f.data)
        if ts.ticket:
            ts.session.escalated, ts.session.handoff_ticket_id = True, ts.ticket.ticket_id
            return
        needs = [r for r in ts.runs if r.result and r.result.needs_handoff]
        if not (ts.escalation or needs):
            return
        if ts.session.handoff_ticket_id:  # never open duplicates
            ts.session.escalated = True
            return
        if ts.escalation:
            reason = ts.escalation.reason
        else:
            try:
                reason = HandoffReason((needs[0].result.handoff_reason or "").strip().lower())  # type: ignore[union-attr]
            except ValueError:
                reason = HandoffReason.AGENT_UNABLE
        ts.ticket = await self._create_ticket(ts, reason)

    async def _create_ticket(self, ts: TurnState, reason: HandoffReason) -> HandoffTicket:
        intents = ",".join(i.value for i in ts.triage.intents) if ts.triage else "n/a"
        summary = output_filter.redact_pii(
            f"Reason: {reason.value}. Intents: {intents}. Latest message: {ts.message[:400]} "
            f"| Recent: {ts.session.recent_transcript(4)[:500]}"
        )
        ticket = await self.backends.tickets.create_ticket(ts.session.customer_id, reason, summary)
        ts.ledger.record("orchestrator", "create_handoff_ticket", {"reason": reason.value}, True, ticket.model_dump(mode="json"), "ticketing")
        ts.session.escalated, ts.session.handoff_ticket_id = True, ticket.ticket_id
        log.warning("handoff reason=%s ticket=%s session=%s", reason.value, ticket.ticket_id, ts.session.session_id)
        return ticket

    async def _deterministic_handoff(self, ts: TurnState, decision: EscalationDecision) -> ChatResponse:
        emit("handoff", reason=decision.reason.value)
        ts.escalation = decision
        if ts.session.handoff_ticket_id:
            reply = (f"Your case is already with our specialist team (ticket {ts.session.handoff_ticket_id}). "
                     "They'll contact you shortly. Anything you add here is shared with them.")
            info = None
        else:
            ticket = await self._create_ticket(ts, decision.reason)
            ts.ticket = ticket
            reply = HANDOFF_TEMPLATES.get(decision.reason, DEFAULT_HANDOFF).format(ticket=ticket.ticket_id, eta=ticket.eta_minutes)
            info = HandoffInfo(ticket_id=ticket.ticket_id, queue=ticket.queue, eta_minutes=ticket.eta_minutes)
        ts.session.unresolved_turns = 0
        mood = AvatarMood.CONCERNED if decision.reason in (HandoffReason.THREAT, HandoffReason.SAFETY) else AvatarMood.EMPATHETIC
        resp = self._response(ts.session, ts.turn_id, reply, HUMAN_BADGE, mood, escalated=True, handoff=info)
        log.info("turn=%s deterministic_handoff reason=%s detail=%s", ts.turn_id, decision.reason.value, decision.detail)
        return resp

    async def _compose_and_verify(self, ts: TurnState) -> str:
        ok_runs = [r for r in ts.runs if r.result]
        if not ok_runs:
            return SAFE_ERROR_REPLY
        corpus = grounding.build_corpus(
            ts.ledger.facts, [ts.message] + [t.text for t in ts.session.history if t.role == "customer"], self.backends.today()
        )
        if len(ok_runs) == 1 and len(ts.runs) == 1 and not ts.ticket:
            candidate = ok_runs[0].result.draft  # type: ignore[union-attr]
        else:
            candidate = await self._compose(ts, ok_runs, feedback="")
        for attempt in range(2):
            candidate = self._append_handoff_line(ts, candidate)
            cleaned = output_filter.clean_reply(candidate, self.settings.max_reply_chars)
            if not self._staged_this_turn(ts):
                # Nothing awaits confirmation, so a "tap the button below to confirm" line would point at a button that isn't there.
                cleaned.text = output_filter.drop_sentences(cleaned.text, output_filter.CONFIRM_PROMPT)
            report = grounding.check_reply(cleaned.text, corpus)
            if report.ok and cleaned.text:
                if cleaned.removed:
                    ts.flags.append(f"output_filtered:{','.join(cleaned.removed)}")
                return cleaned.text
            ts.flags.append(f"grounding_failed:{report.unsupported}")
            log.warning("grounding failed attempt=%s unsupported=%s", attempt, report.unsupported)
            if attempt == 0:
                candidate = await self._compose(
                    ts, ok_runs,
                    feedback=("IMPORTANT: a previous version contained details that could not be verified: "
                              f"{', '.join(report.unsupported) or 'unreadable content'}. Remove them or state only verified facts from the drafts."),
                )
        # still failing: safe fallback + handoff
        if not ts.ticket and not ts.session.handoff_ticket_id:
            ts.ticket = await self._create_ticket(ts, HandoffReason.GROUNDING_FAILURE)
        return self._append_handoff_line(ts, GROUNDING_FALLBACK)

    async def _compose(self, ts: TurnState, runs: list[SubAgentRun], feedback: str) -> str:
        assert ts.triage is not None
        drafts = "\n".join(f"- {r.result.draft}" for r in runs)  # type: ignore[union-attr]
        failed = [r.label for r in ts.runs if r.result is None]
        lines = [
            f"Customer sentiment: {ts.triage.sentiment.value}",
            f"Customer message:\n{injection.wrap_untrusted(ts.message)}",
            f"Drafts to merge (in this order):\n{injection.wrap_untrusted(drafts, 'specialist_drafts')}",
        ]
        if failed:
            lines.append("Some details could not be retrieved right now; say briefly that we're still checking and invite them to try again shortly.")
        if self._staged_this_turn(ts):
            lines.append("Some actions are waiting for the customer's confirmation: end by telling them to tap the button below to confirm.")
        if ts.ticket:
            lines.append(f"A human specialist is taking over: ticket {ts.ticket.ticket_id}, contact within about {ts.ticket.eta_minutes} minutes.")
        agent = build_composer_agent(self.clients.triage, feedback)
        try:
            result = await asyncio.wait_for(agent.run(task="\n\n".join(lines)), timeout=self.settings.agent_timeout_s)
            ts.tokens += _tokens(result)
            msg = result.messages[-1]
            if isinstance(msg, StructuredMessage) and isinstance(msg.content, ComposedReply):
                return msg.content.reply
        except Exception:  # noqa: BLE001
            log.exception("composer failed")
        # deterministic merge as a fallback
        return " ".join(r.result.draft for r in runs)  # type: ignore[union-attr]

    def _append_handoff_line(self, ts: TurnState, text: str) -> str:
        if ts.ticket and ts.ticket.ticket_id not in text:
            text = (text.rstrip() + " " + DEFAULT_HANDOFF.format(ticket=ts.ticket.ticket_id, eta=ts.ticket.eta_minutes)).strip()
        return text

    # ================================================================== payload
    def _finalize(self, ts: TurnState, reply: str) -> ChatResponse:
        assert ts.triage is not None
        results = [r.result for r in ts.runs if r.result]
        escalated = ts.ticket is not None or (ts.session.escalated and any(r.needs_handoff for r in results))
        staged = self._staged_this_turn(ts)

        # avatar mood
        if escalated:
            mood = AvatarMood.CONCERNED
        elif ts.triage.sentiment in (Sentiment.ANGRY, Sentiment.FRUSTRATED):
            mood = AvatarMood.EMPATHETIC
        elif not results or any(r.result is None for r in ts.runs):
            mood = AvatarMood.APOLOGETIC
        elif all(r.outcome_positive and r.resolved for r in results) and not staged:
            mood = AvatarMood.HAPPY  # only when the outcome is good AND done (not merely options offered)
        elif staged:
            mood = AvatarMood.NEUTRAL  # waiting on the customer's confirmation
        else:
            mood = _default_mood(ts.runs)

        # unresolved-complaint accounting (feeds the repeat-unresolved rule)
        all_resolved = bool(results) and all(r.resolved for r in results)
        if escalated:
            ts.session.unresolved_turns = 0
        elif ts.triage.sentiment.is_negative and not all_resolved:
            ts.session.unresolved_turns += 1
        elif all_resolved:
            ts.session.unresolved_turns = 0

        # suggested actions: confirmations first, then validated agent suggestions
        corpus = grounding.build_corpus(ts.ledger.facts, [ts.message])
        sugg: list[SuggestedAction] = []
        for pa in staged:
            sugg.append(SuggestedAction(label=CONFIRM_LABELS.get(pa.kind, "Confirm"), action=ActionType.CONFIRM,
                                        payload={"pending_action_id": pa.pending_action_id}))
        if len(staged) == 1:
            sugg.append(SuggestedAction(label="No, keep as is", action=ActionType.DECLINE,
                                        payload={"pending_action_id": staged[0].pending_action_id}))
        for f in ts.ledger.find("get_invoice"):
            sugg.append(SuggestedAction(label="Download invoice", action=ActionType.DOWNLOAD_INVOICE,
                                        payload={"order_id": f.data["order_id"], "url": f.data["download_url"]}))
        for r in results:
            for a in r.suggested_actions:
                if a.action in (ActionType.CONFIRM, ActionType.DECLINE, ActionType.DOWNLOAD_INVOICE):
                    continue
                payload: dict[str, str] = {}
                if a.order_id:
                    if a.order_id.upper() not in corpus.ids:
                        continue  # never surface an unverified order id
                    payload["order_id"] = a.order_id.upper()
                if a.sku:
                    payload["sku"] = a.sku[:40]
                if a.text:
                    payload["text"] = output_filter.clean_reply(a.text, 120).text
                if a.action is ActionType.QUICK_REPLY and not payload.get("text"):
                    continue
                sugg.append(SuggestedAction(label=a.label[:60], action=a.action, payload=payload))
        if escalated:
            # a human is already on the way: drop "talk to a human", keep next steps the reply may point to (e.g. Start return)
            sugg = [s for s in sugg if s.action is not ActionType.TALK_TO_HUMAN]
        deduped: list[SuggestedAction] = []
        seen: set[tuple[str, str]] = set()
        for s in sugg:
            key = (s.action.value, "" if s.action is ActionType.TALK_TO_HUMAN else json.dumps(s.payload, sort_keys=True))
            if key not in seen:
                seen.add(key)
                deduped.append(s)

        badge = HUMAN_BADGE if escalated else (ts.runs[0].agent_id, ts.runs[0].label)
        handoff = HandoffInfo(ticket_id=ts.ticket.ticket_id, queue=ts.ticket.queue, eta_minutes=ts.ticket.eta_minutes) if ts.ticket else None
        log.info(
            "turn=%s session=%s intents=%s agents=%s tools=%s escalated=%s flags=%s tokens=%s msg=%r",
            ts.turn_id, ts.session.session_id, [i.value for i in ts.triage.intents], [r.agent_id for r in ts.runs],
            [f"{f.agent}:{f.tool}:{'ok' if f.ok else 'err'}" for f in ts.ledger.facts], escalated, ts.flags, ts.tokens,
            output_filter.redact_pii(ts.message[:200]),
        )
        return self._response(ts.session, ts.turn_id, reply, badge, mood, deduped[:5],
                              contributing=[r.agent_id for r in ts.runs], escalated=escalated, handoff=handoff)

    def _staged_this_turn(self, ts: TurnState) -> list:
        return [p for k, p in ts.session.pending_actions.items() if k not in ts.pending_before]

    def _response(self, session: SessionState, turn_id: str, reply: str, badge: tuple[str, str], mood: AvatarMood,
                  suggested: list[SuggestedAction] | None = None, *, contributing: list[str] | None = None,
                  escalated: bool = False, handoff: HandoffInfo | None = None) -> ChatResponse:
        return ChatResponse(
            reply=reply, active_agent=ActiveAgent(id=badge[0], label=badge[1]), contributing_agents=contributing or [],
            avatar_mood=mood, suggested_actions=suggested or [], escalated=escalated, handoff=handoff,
            session_id=session.session_id, turn_id=turn_id,
        )

    @staticmethod
    def _starter_actions() -> list[SuggestedAction]:
        return [
            SuggestedAction(label="Track my order", action=ActionType.QUICK_REPLY, payload={"text": "Where is my order?"}),
            SuggestedAction(label="Return an item", action=ActionType.QUICK_REPLY, payload={"text": "I want to return an item."}),
            SuggestedAction(label="Payment issue", action=ActionType.QUICK_REPLY, payload={"text": "I have a payment issue."}),
        ]

    async def _max_claimed_order_value(self, customer_id: str, order_ids: list[str]) -> float:
        best = 0.0
        for oid in order_ids[:5]:
            o = await self.backends.orders.get_order(customer_id, norm_order_id(oid))
            if o:
                best = max(best, o.total_inr)
        return best


def _default_mood(runs: list[SubAgentRun]) -> AvatarMood:
    spec = by_id(runs[0].agent_id) if runs else None
    return spec.default_mood if spec else AvatarMood.NEUTRAL


def _tokens(result: TaskResult) -> int:
    total = 0
    for m in result.messages:
        u = getattr(m, "models_usage", None)
        if u:
            total += u.prompt_tokens + u.completion_tokens
    return total
