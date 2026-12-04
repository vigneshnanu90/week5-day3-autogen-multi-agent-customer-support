"""Refund Policy tools: return eligibility, refund status, pickup status, return request."""

from typing import Annotated, Literal

from autogen_core.tools import FunctionTool

from app.schemas.tools import ActionResult, ErrorCode, PickupStatus, RefundStatus, ReturnEligibility
from app.tools.base import ToolContext, ToolError, make_tool
from app.tools.rules import NON_RETURNABLE_CATEGORIES, return_window_days, window_end


async def compute_return_eligibility(ctx: ToolContext, order_id: str, item_id: str) -> ReturnEligibility:
    order = await ctx.require_order(order_id)
    item = next((i for i in order.items if i.item_id.upper() == item_id.strip().upper()), None)
    if item is None:
        raise ToolError(ErrorCode.INVALID_INPUT, f"Item {item_id} is not part of {order.order_id}. Items: {[i.item_id for i in order.items]}")
    days = return_window_days(item.category)
    ends = window_end(order.delivered_at, days)
    cod = order.payment_method.lower().startswith("cash")
    options = ["store_credit", "bank_transfer"] if cod else ["original_payment_method", "store_credit"]

    def result(eligible: bool, reason: str) -> ReturnEligibility:
        return ReturnEligibility(order_id=order.order_id, item_id=item.item_id, eligible=eligible, window_days=days,
                                 window_ends=ends, reason=reason, refund_options=options if eligible else [])

    if order.status.value != "delivered" or order.delivered_at is None:
        return result(False, f"Returns open after delivery; order status is {order.status.value}.")
    if item.category in NON_RETURNABLE_CATEGORIES:
        return result(False, "This item category is non-returnable.")
    if item.status != "ok":
        return result(False, f"A request already exists for this item ({item.status}).")
    if ends and ctx.backends.today() > ends:
        return result(False, f"The {days}-day return window has ended.")
    return result(True, f"Within the {days}-day return window.")


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def check_return_eligibility(order_id: Annotated[str, "Order ID"], item_id: Annotated[str, "item_id from get_order"]) -> ReturnEligibility:
        return await compute_return_eligibility(ctx, order_id, item_id)

    async def get_refund_status(order_id: Annotated[str, "Order ID"]) -> RefundStatus | dict:
        order = await ctx.require_order(order_id)
        r = await ctx.backends.orders.get_refund(ctx.customer_id, order.order_id)
        if r is None:
            return {"order_id": order.order_id, "refund_exists": False}
        return r

    async def get_return_pickup(order_id: Annotated[str, "Order ID"]) -> PickupStatus | dict:
        order = await ctx.require_order(order_id)
        p = await ctx.backends.orders.get_pickup(ctx.customer_id, order.order_id)
        if p is None:
            return {"order_id": order.order_id, "pickup_exists": False}
        return p

    async def request_return(
        order_id: Annotated[str, "Order ID"],
        item_id: Annotated[str, "item_id"],
        refund_method: Annotated[Literal["original_payment_method", "store_credit", "bank_transfer"], "One of the refund_options from check_return_eligibility"],
    ) -> ActionResult:
        el = await compute_return_eligibility(ctx, order_id, item_id)
        if not el.eligible:
            raise ToolError(ErrorCode.NOT_ALLOWED, el.reason)
        if refund_method not in el.refund_options:
            raise ToolError(ErrorCode.INVALID_INPUT, f"Refund method must be one of {el.refund_options}.")
        return ctx.stage_action("request_return", {"order_id": el.order_id, "item_id": el.item_id, "refund_method": refund_method},
                                f"return item {el.item_id} from {el.order_id} with refund to {refund_method.replace('_', ' ')}")

    return {
        "check_return_eligibility": make_tool(ctx, check_return_eligibility, "Check if an item can be returned: window, end date, reason, refund options.", "order_db+policy"),
        "get_refund_status": make_tool(ctx, get_refund_status, "Refund amount, method, status and expected date for an order.", "payments_db"),
        "get_return_pickup": make_tool(ctx, get_return_pickup, "Return pickup status for an order.", "courier_api"),
        "request_return": make_tool(ctx, request_return, "Stage a return + pickup for an eligible item (customer must confirm).", "order_db"),
    }
