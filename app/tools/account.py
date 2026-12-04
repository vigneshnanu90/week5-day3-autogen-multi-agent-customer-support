"""Account, Security & Fraud tools. Never ask for or echo OTPs, passwords or full card numbers."""

from typing import Annotated, Literal

from autogen_core.tools import FunctionTool

from app.schemas.tools import AccountStatus, ActionResult, OtpResult, SavedAddress, TicketRef
from app.tools.base import ToolContext, make_tool


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def get_account_status() -> AccountStatus:
        return await ctx.backends.accounts.status(ctx.customer_id)

    async def resend_otp(channel: Annotated[Literal["sms", "email"], "Where to send the OTP"]) -> OtpResult:
        sent, retry, dest = await ctx.backends.accounts.send_otp(ctx.customer_id, channel)
        return OtpResult(channel=channel, sent=sent, retry_after_seconds=retry, destination_masked=dest)

    async def list_saved_addresses() -> list[SavedAddress]:
        return await ctx.backends.accounts.addresses(ctx.customer_id)

    async def flag_suspicious_order(order_id: Annotated[str, "Order the customer does not recognise"], note: Annotated[str, "What the customer reported"]) -> TicketRef:
        order = await ctx.require_order(order_id)
        tid = await ctx.backends.tickets.create_queue_ticket(ctx.customer_id, "fraud_review", note[:300], order.order_id)
        return TicketRef(ticket_id=tid, queue="fraud_review", eta_hours=4)

    async def lock_account() -> ActionResult:
        return ctx.stage_action("lock_account", {}, "lock the account and sign out all devices")

    return {
        "get_account_status": make_tool(ctx, get_account_status, "Lock state, 2FA, last login and failed attempts (masked contact info).", "identity"),
        "resend_otp": make_tool(ctx, resend_otp, "Send a fresh login OTP to the registered phone/email.", "identity"),
        "list_saved_addresses": make_tool(ctx, list_saved_addresses, "List saved addresses (masked).", "account_db"),
        "flag_suspicious_order": make_tool(ctx, flag_suspicious_order, "Send an unrecognised order to the fraud team.", "fraud"),
        "lock_account": make_tool(ctx, lock_account, "Stage locking the account (customer must confirm).", "identity"),
    }
