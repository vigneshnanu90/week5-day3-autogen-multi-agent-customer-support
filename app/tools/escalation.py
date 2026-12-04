"""Negative Review & Escalation tools: complaint history, policy-capped goodwill, human handoff."""

from typing import Annotated, Literal

from autogen_core.tools import FunctionTool

from app.schemas.handoff import HandoffReason, HandoffTicket
from app.schemas.tools import ComplaintHistory, ErrorCode, GoodwillOffer
from app.tools.base import ToolContext, ToolError, make_tool
from app.tools.rules import GOODWILL_CAPS_INR

HandoffReasonLiteral = Literal[
    "threat", "legal", "chargeback", "safety", "repeat_unresolved", "vip_high_value", "churn_risk",
    "customer_requested", "fraud", "agent_unable",
]


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def get_complaint_history() -> ComplaintHistory:
        return await ctx.backends.accounts.complaint_history(ctx.customer_id)

    async def offer_goodwill(
        order_id: Annotated[str, "Order ID the inconvenience relates to"],
        reason: Annotated[Literal["delay", "damaged_or_wrong", "repeat_issue"], "Why goodwill is warranted"],
    ) -> GoodwillOffer:
        order = await ctx.require_order(order_id)
        if any(p.kind == "goodwill_credit" and p.params.get("order_id") == order.order_id for p in ctx.session.pending_actions.values()):
            raise ToolError(ErrorCode.NOT_ALLOWED, "A goodwill offer for this order is already pending.")
        if reason == "delay":
            sh = await ctx.backends.courier.get_shipment(order.order_id)
            late_days = (sh.eta - sh.original_eta).days if sh and sh.eta and sh.original_eta else 0
            failed = order.status.value == "delivery_failed"
            if late_days <= 2 and not failed and not (sh and sh.delayed and sh.eta is None):
                raise ToolError(ErrorCode.NOT_ALLOWED, "Policy allows delay goodwill only when delivery is more than 2 days late.")
        elif reason == "damaged_or_wrong" and order.status.value != "delivered":
            raise ToolError(ErrorCode.NOT_ALLOWED, "Damage/wrong-item goodwill applies to delivered orders.")
        elif reason == "repeat_issue":
            hist = await ctx.backends.accounts.complaint_history(ctx.customer_id)
            if hist.complaints_last_90d < 1:
                raise ToolError(ErrorCode.NOT_ALLOWED, "No earlier complaints on record.")
        amount = min(GOODWILL_CAPS_INR[reason], ctx.settings.goodwill_max_inr)
        pa = ctx.session.stage("goodwill_credit", {"order_id": order.order_id, "amount_inr": amount, "reason": reason},
                               f"add INR {amount:.0f} store credit as an apology for {order.order_id}", ctx.agent_id)
        return GoodwillOffer(order_id=order.order_id, offer_type="store_credit", amount_inr=amount,
                             pending_action_id=pa.pending_action_id,
                             note="Offer only; credited after the customer taps Accept.")

    async def create_handoff_ticket(
        reason: Annotated[HandoffReasonLiteral, "Why a human must take over"],
        summary: Annotated[str, "2-3 sentence neutral summary for the human agent (no speculation)"],
        order_id: Annotated[str | None, "Related order ID if any"],
    ) -> HandoffTicket:
        if order_id:
            order_id = (await ctx.require_order(order_id)).order_id
        return await ctx.backends.tickets.create_ticket(ctx.customer_id, HandoffReason(reason), summary, order_id)

    return {
        "get_complaint_history": make_tool(ctx, get_complaint_history, "Customer's open/recent complaints, VIP flag and lifetime value.", "crm"),
        "offer_goodwill": make_tool(ctx, offer_goodwill, "Create a policy-capped store-credit goodwill offer (customer must accept).", "crm+policy"),
        "create_handoff_ticket": make_tool(ctx, create_handoff_ticket, "Hand the conversation to a human specialist; returns ticket and ETA.", "ticketing"),
    }
