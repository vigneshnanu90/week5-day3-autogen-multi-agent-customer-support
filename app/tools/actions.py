"""Executors for staged write actions. They run only when the customer clicks Confirm
(ChatRequest.action = confirm + pending_action_id), never on an LLM's say-so, and they
re-validate preconditions at execution time (the order may have shipped since staging).
Replies are templated from backend data, so they cannot contain invented facts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable

from app.data.interfaces import Backends
from app.schemas.api import ActionType, AvatarMood, SuggestedAction
from app.session import PendingAction
from app.tools.rules import CANCELLABLE_STATUSES, EDITABLE_STATUSES, REATTEMPT_STATUSES


@dataclass
class ExecutionResult:
    ok: bool
    reply: str
    mood: AvatarMood
    suggested_actions: list[SuggestedAction] = field(default_factory=list)


def _inr(x: float) -> str:
    return f"₹{x:,.0f}" if float(x).is_integer() else f"₹{x:,.2f}"


def _refund_eta(method: str) -> str:
    m = method.lower()
    if "upi" in m or "net" in m:
        return "3-5 business days"
    if "card" in m:
        return "5-7 business days"
    return "5-7 business days"


Executor = Callable[[Backends, str, dict], Awaitable[ExecutionResult]]


def _fail(msg: str) -> ExecutionResult:
    return ExecutionResult(False, msg, AvatarMood.APOLOGETIC)


async def _cancel(b: Backends, cid: str, p: dict) -> ExecutionResult:
    order = await b.orders.get_order(cid, p["order_id"])
    if not order or order.status.value not in CANCELLABLE_STATUSES:
        return _fail("Sorry, this order has just been dispatched, so it can no longer be cancelled. You can refuse the delivery or return it once it arrives.")
    items = p.get("item_ids")
    if items:
        for iid in items:
            await b.orders.set_item_status(order.order_id, iid, "cancelled")
        amount = sum(i.unit_price_inr * i.quantity for i in order.items if i.item_id in items)
        if len(items) == len(order.items):
            await b.orders.set_order_status(order.order_id, "cancelled")
    else:
        await b.orders.set_order_status(order.order_id, "cancelled")
        amount = order.total_inr
    if order.payment_method.lower().startswith("cash"):
        refund = "As this was Cash on Delivery, there is nothing to refund."
    else:
        refund = f"A refund of {_inr(amount)} will go back to your {order.payment_method} within {_refund_eta(order.payment_method)}."
    return ExecutionResult(True, f"Done! Your cancellation for {order.order_id} is confirmed. {refund}", AvatarMood.HAPPY)


async def _modify(b: Backends, cid: str, p: dict) -> ExecutionResult:
    order = await b.orders.get_order(cid, p["order_id"])
    if not order or order.status.value not in EDITABLE_STATUSES:
        return _fail("Sorry, this order is already being packed, so items can no longer be changed.")
    await b.orders.update_item(order.order_id, p["item_id"], p.get("quantity"), p.get("variant"))
    return ExecutionResult(True, f"Done! Your order {order.order_id} has been updated.", AvatarMood.HAPPY)


async def _reschedule(b: Backends, cid: str, p: dict) -> ExecutionResult:
    order = await b.orders.get_order(cid, p["order_id"])
    if not order or order.status.value not in REATTEMPT_STATUSES:
        return _fail("Sorry, this order is no longer waiting for a redelivery.")
    slots = {s.slot_id: s for s in await b.courier.get_slots(order.order_id)}
    if p["slot_id"] not in slots or not await b.courier.reschedule(order.order_id, p["slot_id"]):
        return _fail("Sorry, that delivery slot is no longer available. Please pick another one.")
    s = slots[p["slot_id"]]
    return ExecutionResult(True, f"Done! Redelivery of {order.order_id} is booked for {s.day.strftime('%d %b')} between {s.window}.", AvatarMood.HAPPY,
                           [SuggestedAction(label="Track order", action=ActionType.TRACK_ORDER, payload={"order_id": order.order_id})])


async def _address(b: Backends, cid: str, p: dict) -> ExecutionResult:
    order = await b.orders.get_order(cid, p["order_id"])
    if not order or order.status.dispatched:
        return _fail("Sorry, the order has just been dispatched, so the address can no longer be changed.")
    await b.orders.set_shipping_address(order.order_id, p["address_id"])
    return ExecutionResult(True, f"Done! {order.order_id} will be delivered to your selected saved address.", AvatarMood.HAPPY)


async def _return(b: Backends, cid: str, p: dict) -> ExecutionResult:
    order = await b.orders.get_order(cid, p["order_id"])
    item = next((i for i in order.items if i.item_id == p["item_id"]), None) if order else None
    if not order or not item or item.status != "ok":
        return _fail("Sorry, this item is no longer eligible for a return.")
    pickup_id = await b.orders.create_return(order.order_id, item.item_id, p["refund_method"])
    when = "instantly as store credit" if p["refund_method"] == "store_credit" else f"within {_refund_eta(order.payment_method)} after pickup"
    return ExecutionResult(True, f"Your return for {item.name} is booked (pickup {pickup_id}, tomorrow). Your refund of {_inr(item.unit_price_inr * item.quantity)} will be processed {when} once the item passes the quality check.", AvatarMood.HAPPY)


async def _exchange(b: Backends, cid: str, p: dict) -> ExecutionResult:
    order = await b.orders.get_order(cid, p["order_id"])
    item = next((i for i in order.items if i.item_id == p["item_id"]), None) if order else None
    if not order or not item or item.status != "ok" or not await b.catalog.variant_stock(item.sku, p["new_variant"]):
        return _fail("Sorry, that exchange can no longer be placed (the size may have just sold out).")
    ref = await b.orders.create_replacement(order.order_id, item.item_id, f"exchange to {p['new_variant']}")
    return ExecutionResult(True, f"Your exchange is confirmed ({ref}). We'll pick up the current {item.name} and deliver size {p['new_variant']}.", AvatarMood.HAPPY)


async def _replacement(b: Backends, cid: str, p: dict) -> ExecutionResult:
    order = await b.orders.get_order(cid, p["order_id"])
    if not order:
        return _fail("Sorry, I couldn't place that replacement.")
    ref = await b.orders.create_replacement(order.order_id, p["item_id"], p["reason"])
    return ExecutionResult(True, f"Your free replacement is confirmed ({ref}). We'll collect the faulty item when the new one is delivered.", AvatarMood.HAPPY)


async def _goodwill(b: Backends, cid: str, p: dict) -> ExecutionResult:
    await b.accounts.credit_wallet(cid, float(p["amount_inr"]))
    return ExecutionResult(True, f"Thank you for your patience. {_inr(p['amount_inr'])} store credit has been added to your wallet.", AvatarMood.HAPPY)


async def _redeem(b: Backends, cid: str, p: dict) -> ExecutionResult:
    try:
        await b.promos.redeem_points(cid, int(p["points"]))
    except ValueError:
        return _fail("Sorry, you no longer have enough points for that redemption.")
    w = await b.payments.get_wallet(cid)
    return ExecutionResult(True, f"Done! {p['points']} points were converted. Your wallet balance is now {_inr(w.balance_inr)}.", AvatarMood.HAPPY)


async def _lock(b: Backends, cid: str, p: dict) -> ExecutionResult:
    await b.accounts.lock(cid)
    return ExecutionResult(True, "Your account is now locked and all devices are signed out. Please reset your password to unlock it.", AvatarMood.NEUTRAL,
                           [SuggestedAction(label="Reset password", action=ActionType.RESET_PASSWORD)])


EXECUTORS: dict[str, Executor] = {
    "cancel_order": _cancel,
    "modify_order_item": _modify,
    "reschedule_delivery": _reschedule,
    "update_shipping_address": _address,
    "request_return": _return,
    "request_exchange": _exchange,
    "create_replacement": _replacement,
    "goodwill_credit": _goodwill,
    "redeem_points": _redeem,
    "lock_account": _lock,
}

CONFIRM_LABELS: dict[str, str] = {
    "cancel_order": "Confirm cancellation",
    "modify_order_item": "Confirm change",
    "reschedule_delivery": "Confirm new slot",
    "update_shipping_address": "Confirm address",
    "request_return": "Confirm return",
    "request_exchange": "Confirm exchange",
    "create_replacement": "Confirm replacement",
    "goodwill_credit": "Accept credit",
    "redeem_points": "Confirm redemption",
    "lock_account": "Lock my account",
}


async def execute(b: Backends, customer_id: str, pa: PendingAction) -> ExecutionResult:
    executor = EXECUTORS.get(pa.kind)
    if executor is None:
        return _fail("Sorry, I couldn't complete that action.")
    return await executor(b, customer_id, pa.params)
