"""Order Tracking tools (also reused by other order-centric agents)."""

from typing import Annotated, Any

from autogen_core.tools import FunctionTool

from app.schemas.tools import ErrorCode, OrderSummary, ShipmentStatus
from app.tools.base import ToolContext, ToolError, make_tool

SRC = "order_db"


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def get_order(order_id: Annotated[str, "Order ID as given by the customer, e.g. ORD-100202"]) -> OrderSummary:
        return await ctx.require_order(order_id)

    async def list_recent_orders() -> list[dict[str, Any]]:
        orders = await ctx.backends.orders.list_recent_orders(ctx.customer_id, limit=5)
        return [dict(order_id=o.order_id, status=o.status.value, placed_at=o.placed_at.date().isoformat(),
                     items=[i.name for i in o.items], total_inr=o.total_inr) for o in orders]

    async def track_shipment(order_id: Annotated[str, "Order ID"]) -> ShipmentStatus | dict[str, Any]:
        order = await ctx.require_order(order_id)
        if not order.status.dispatched:
            return {"order_id": order.order_id, "dispatched": False, "status": order.status.value,
                    "note": "Not dispatched yet, so there is no tracking number."}
        shipment = await ctx.backends.courier.get_shipment(order.order_id)
        if shipment is None:
            raise ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, "Courier tracking is not available yet for this order.")
        return shipment

    return {
        "get_order": make_tool(ctx, get_order, "Fetch an order's status, items, totals and dates for the signed-in customer.", SRC),
        "list_recent_orders": make_tool(ctx, list_recent_orders, "List the signed-in customer's 5 most recent orders (use when no order ID was given).", SRC),
        "track_shipment": make_tool(ctx, track_shipment, "Live courier tracking: AWB, courier, hub scans, current and original ETA, delay flag.", "courier_api"),
    }
