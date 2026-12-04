"""Payment, Invoice & Billing tools."""

from datetime import timedelta
from typing import Annotated

from autogen_core.tools import FunctionTool

from app.schemas.tools import Balance, DuplicateChargeCheck, ErrorCode, InvoiceLink, PaymentRecord
from app.tools.base import ToolContext, ToolError, make_tool

REVERSAL_DAYS = 7


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def get_payment_status(order_id: Annotated[str, "Order ID"]) -> list[PaymentRecord]:
        order = await ctx.require_order(order_id)
        return await ctx.backends.payments.get_payments(order.order_id)

    async def detect_duplicate_charge(order_id: Annotated[str, "Order ID"]) -> DuplicateChargeCheck:
        order = await ctx.require_order(order_id)
        captured = [p for p in await ctx.backends.payments.get_payments(order.order_id) if p.status == "captured"]
        extra = round(sum(p.amount_inr for p in captured) - order.total_inr, 2)
        dup = len(captured) > 1 and extra > 0
        return DuplicateChargeCheck(
            order_id=order.order_id, duplicate_found=dup, duplicate_amount_inr=extra if dup else 0.0,
            auto_reversal_expected_by=(max(p.at for p in captured).date() + timedelta(days=REVERSAL_DAYS)) if dup else None,
        )

    async def get_invoice(order_id: Annotated[str, "Order ID"]) -> InvoiceLink:
        order = await ctx.require_order(order_id)
        inv = await ctx.backends.payments.get_invoice(order.order_id)
        if inv is None:
            raise ToolError(ErrorCode.NOT_ALLOWED, "The tax invoice is generated when the order is dispatched.")
        return inv

    async def get_wallet_balance() -> Balance:
        return await ctx.backends.payments.get_wallet(ctx.customer_id)

    async def get_gift_card_balance(card_last4: Annotated[str, "Last 4 digits of the gift card (never ask for the full number)"]) -> Balance:
        if not (card_last4.isdigit() and len(card_last4) == 4):
            raise ToolError(ErrorCode.INVALID_INPUT, "Provide exactly the last 4 digits.")
        bal = await ctx.backends.payments.get_gift_card(ctx.customer_id, card_last4)
        if bal is None:
            raise ToolError(ErrorCode.NOT_FOUND, "No gift card ending in those digits is linked to this account.")
        return bal

    return {
        "get_payment_status": make_tool(ctx, get_payment_status, "Payment attempts/captures for an order.", "payment_gateway"),
        "detect_duplicate_charge": make_tool(ctx, detect_duplicate_charge, "Check if an order was charged more than once and when the reversal is due.", "payment_gateway"),
        "get_invoice": make_tool(ctx, get_invoice, "GST/tax invoice number and download link for an order.", "billing"),
        "get_wallet_balance": make_tool(ctx, get_wallet_balance, "Customer's wallet/store-credit balance.", "wallet"),
        "get_gift_card_balance": make_tool(ctx, get_gift_card_balance, "Balance of a linked gift card by last 4 digits.", "wallet"),
    }
