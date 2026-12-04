"""Order Cancellation & Modification tools."""

from typing import Annotated, Any

from autogen_core.tools import FunctionTool

from app.schemas.tools import ActionResult, ErrorCode, SplitInfo
from app.tools.base import ToolContext, ToolError, make_tool
from app.tools.rules import CANCELLABLE_STATUSES, EDITABLE_STATUSES, MAX_ITEM_QTY


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def cancel_order(
        order_id: Annotated[str, "Order ID"],
        reason: Annotated[str, "Customer's reason, short"],
        item_ids: Annotated[list[str] | None, "Item IDs for a partial cancellation; null cancels the whole order"],
    ) -> ActionResult:
        order = await ctx.require_order(order_id)
        if order.status.value not in CANCELLABLE_STATUSES:
            raise ToolError(ErrorCode.NOT_ALLOWED, f"Order is {order.status.value}; cancellation is only possible before dispatch.")
        known = {i.item_id for i in order.items}
        items = [i.strip().upper() for i in (item_ids or [])]
        if any(i not in known for i in items):
            raise ToolError(ErrorCode.INVALID_INPUT, f"Unknown item IDs. Items in this order: {sorted(known)}")
        what = f"items {', '.join(items)} of {order.order_id}" if items and set(items) != known else f"the whole order {order.order_id}"
        return ctx.stage_action("cancel_order", {"order_id": order.order_id, "item_ids": items or None, "reason": reason[:200]},
                                f"cancel {what}")

    async def modify_order_item(
        order_id: Annotated[str, "Order ID"],
        item_id: Annotated[str, "item_id"],
        quantity: Annotated[int | None, "New quantity (1-5) or null"],
        variant: Annotated[str | None, "New size/variant or null"],
    ) -> ActionResult:
        order = await ctx.require_order(order_id)
        if order.status.value not in EDITABLE_STATUSES:
            raise ToolError(ErrorCode.NOT_ALLOWED, f"Order is {order.status.value}; items can only be edited while the order is placed.")
        item = next((i for i in order.items if i.item_id == item_id.strip().upper()), None)
        if item is None:
            raise ToolError(ErrorCode.INVALID_INPUT, "Item not in this order.")
        if quantity is None and variant is None:
            raise ToolError(ErrorCode.INVALID_INPUT, "Provide a new quantity or variant.")
        if quantity is not None and not 1 <= quantity <= MAX_ITEM_QTY:
            raise ToolError(ErrorCode.INVALID_INPUT, f"Quantity must be between 1 and {MAX_ITEM_QTY}.")
        if variant is not None:
            stock = await ctx.backends.catalog.variant_stock(item.sku, variant)
            if not stock:
                raise ToolError(ErrorCode.NOT_ALLOWED, f"Variant {variant} is unavailable or out of stock.")
        change = ", ".join(x for x in [f"quantity {quantity}" if quantity else "", f"variant {variant}" if variant else ""] if x)
        return ctx.stage_action("modify_order_item", {"order_id": order.order_id, "item_id": item.item_id, "quantity": quantity, "variant": variant},
                                f"change {item.name} in {order.order_id} to {change}")

    async def get_split_shipments(order_id: Annotated[str, "Order ID"]) -> SplitInfo:
        order = await ctx.require_order(order_id)
        sh = await ctx.backends.courier.get_shipment(order.order_id)
        shipments: list[dict[str, Any]] = []
        if sh:
            shipments.append({"awb": sh.awb, "status": sh.status, "items": [i.item_id for i in order.items]})
        return SplitInfo(order_id=order.order_id, shipments=shipments)

    return {
        "cancel_order": make_tool(ctx, cancel_order, "Stage full or partial cancellation before dispatch (customer must confirm).", "order_db"),
        "modify_order_item": make_tool(ctx, modify_order_item, "Stage a quantity/variant change while the order is placed (customer must confirm).", "order_db"),
        "get_split_shipments": make_tool(ctx, get_split_shipments, "Show how an order is split into packages and their tracking numbers.", "courier_api"),
    }
