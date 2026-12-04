"""Order Delivery tools: reattempt slots, address change before dispatch, courier escalation."""

from typing import Annotated

from autogen_core.tools import FunctionTool

from app.schemas.tools import ActionResult, ErrorCode, SavedAddress, SlotList, TicketRef
from app.tools.base import ToolContext, ToolError, make_tool
from app.tools.rules import REATTEMPT_STATUSES


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def get_delivery_slots(order_id: Annotated[str, "Order ID"]) -> SlotList:
        order = await ctx.require_order(order_id)
        if order.status.value not in REATTEMPT_STATUSES:
            raise ToolError(ErrorCode.NOT_ALLOWED, f"Reattempt slots are only available after a missed delivery (status is {order.status.value}).")
        return SlotList(order_id=order.order_id, slots=await ctx.backends.courier.get_slots(order.order_id))

    async def reschedule_delivery(order_id: Annotated[str, "Order ID"], slot_id: Annotated[str, "slot_id from get_delivery_slots"]) -> ActionResult:
        order = await ctx.require_order(order_id)
        if order.status.value not in REATTEMPT_STATUSES:
            raise ToolError(ErrorCode.NOT_ALLOWED, "This order is not awaiting a delivery reattempt.")
        slots = {s.slot_id: s for s in await ctx.backends.courier.get_slots(order.order_id)}
        if slot_id not in slots:
            raise ToolError(ErrorCode.INVALID_INPUT, "Unknown slot_id; call get_delivery_slots first.")
        s = slots[slot_id]
        return ctx.stage_action("reschedule_delivery", {"order_id": order.order_id, "slot_id": slot_id},
                                f"reschedule delivery of {order.order_id} to {s.day.isoformat()} {s.window}")

    async def list_saved_addresses() -> list[SavedAddress]:
        return await ctx.backends.accounts.addresses(ctx.customer_id)

    async def update_shipping_address(order_id: Annotated[str, "Order ID"], address_id: Annotated[str, "address_id from list_saved_addresses"]) -> ActionResult:
        order = await ctx.require_order(order_id)
        if order.status.dispatched:
            raise ToolError(ErrorCode.NOT_ALLOWED, "The order has already been dispatched, so the address can no longer be changed.")
        addrs = {a.address_id: a for a in await ctx.backends.accounts.addresses(ctx.customer_id)}
        if address_id not in addrs:
            raise ToolError(ErrorCode.INVALID_INPUT, "That address is not saved on this account.")
        if addrs[address_id].city.lower() != order.shipping_city.lower():
            raise ToolError(ErrorCode.NOT_ALLOWED, "Address changes are only allowed within the same city.")
        return ctx.stage_action("update_shipping_address", {"order_id": order.order_id, "address_id": address_id},
                                f"deliver {order.order_id} to saved address '{addrs[address_id].label}'")

    async def raise_courier_escalation(order_id: Annotated[str, "Order ID"], issue: Annotated[str, "Short description of the delivery problem"]) -> TicketRef:
        order = await ctx.require_order(order_id)
        if not order.status.dispatched or order.status.value == "delivered":
            raise ToolError(ErrorCode.NOT_ALLOWED, "Courier escalations are only for shipments in transit or with failed delivery.")
        tid = await ctx.backends.courier.raise_escalation(order.order_id, issue[:300])
        return TicketRef(ticket_id=tid, queue="courier_escalations", eta_hours=24)

    return {
        "get_delivery_slots": make_tool(ctx, get_delivery_slots, "List delivery reattempt slots after a missed delivery.", "courier_api"),
        "reschedule_delivery": make_tool(ctx, reschedule_delivery, "Stage a delivery reattempt in a chosen slot (customer must confirm).", "courier_api"),
        "list_saved_addresses": make_tool(ctx, list_saved_addresses, "List the customer's saved addresses (masked).", "account_db"),
        "update_shipping_address": make_tool(ctx, update_shipping_address, "Stage a change of delivery address to a saved address, only before dispatch (customer must confirm).", "order_db"),
        "raise_courier_escalation": make_tool(ctx, raise_courier_escalation, "Open a courier escalation ticket for a delayed/stuck/failed shipment.", "courier_api"),
    }
