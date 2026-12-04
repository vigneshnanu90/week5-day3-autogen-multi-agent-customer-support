"""Exchange & Damaged/Wrong Item tools."""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from autogen_core.tools import FunctionTool

from app.schemas.tools import ActionResult, ErrorCode, ExchangeEligibility, VariantStock
from app.tools.base import ToolContext, ToolError, make_tool
from app.tools.rules import DAMAGE_REPORT_HOURS, ELECTRONICS_DOA_DAYS, return_window_days, window_end


async def compute_exchange_eligibility(ctx: ToolContext, order_id: str, item_id: str) -> tuple[ExchangeEligibility, str]:
    order = await ctx.require_order(order_id)
    item = next((i for i in order.items if i.item_id == item_id.strip().upper()), None)
    if item is None:
        raise ToolError(ErrorCode.INVALID_INPUT, f"Item not in this order. Items: {[i.item_id for i in order.items]}")
    ends = window_end(order.delivered_at, return_window_days(item.category))

    def res(ok: bool, reason: str) -> tuple[ExchangeEligibility, str]:
        return ExchangeEligibility(order_id=order.order_id, item_id=item.item_id, eligible=ok, window_ends=ends, reason=reason), item.sku

    if order.status.value != "delivered":
        return res(False, f"Exchanges open after delivery; order is {order.status.value}.")
    if item.status != "ok":
        return res(False, f"A request already exists for this item ({item.status}).")
    if not item.variant:
        return res(False, "This item has no size/colour variants to exchange.")
    if ends and ctx.backends.today() > ends:
        return res(False, "The exchange window has ended.")
    return res(True, "Eligible for one size/colour exchange.")


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def check_exchange_eligibility(order_id: Annotated[str, "Order ID"], item_id: Annotated[str, "item_id"]) -> ExchangeEligibility:
        return (await compute_exchange_eligibility(ctx, order_id, item_id))[0]

    async def check_variant_stock(sku: Annotated[str, "Product SKU"], variant: Annotated[str, "Size/colour, e.g. 'UK 10' or 'L'"]) -> VariantStock:
        qty = await ctx.backends.catalog.variant_stock(sku, variant)
        if qty is None:
            raise ToolError(ErrorCode.NOT_FOUND, f"No variant '{variant}' for SKU {sku}.")
        return VariantStock(sku=sku.upper(), variant=variant, in_stock=qty > 0, quantity=qty)

    async def request_exchange(order_id: Annotated[str, "Order ID"], item_id: Annotated[str, "item_id"], new_variant: Annotated[str, "Requested size/colour"]) -> ActionResult:
        el, sku = await compute_exchange_eligibility(ctx, order_id, item_id)
        if not el.eligible:
            raise ToolError(ErrorCode.NOT_ALLOWED, el.reason)
        qty = await ctx.backends.catalog.variant_stock(sku, new_variant)
        if not qty:
            raise ToolError(ErrorCode.NOT_ALLOWED, f"{new_variant} is out of stock; offer a return and refund instead.")
        return ctx.stage_action("request_exchange", {"order_id": el.order_id, "item_id": el.item_id, "new_variant": new_variant},
                                f"exchange item {el.item_id} from {el.order_id} for size/variant {new_variant}")

    async def report_damaged_or_wrong_item(
        order_id: Annotated[str, "Order ID"],
        item_id: Annotated[str, "item_id"],
        issue: Annotated[Literal["damaged", "defective", "wrong_item"], "Type of problem"],
        description: Annotated[str, "Customer's description"],
        photo_urls: Annotated[list[str], "Uploaded photo URLs (required for damaged/wrong_item)"],
    ) -> ActionResult:
        order = await ctx.require_order(order_id)
        item = next((i for i in order.items if i.item_id == item_id.strip().upper()), None)
        if item is None:
            raise ToolError(ErrorCode.INVALID_INPUT, "Item not in this order.")
        if order.status.value != "delivered" or order.delivered_at is None:
            raise ToolError(ErrorCode.NOT_ALLOWED, "Item problems can be reported after delivery.")
        age = datetime.now() - order.delivered_at
        doa = issue == "defective" and item.category == "electronics" and age <= timedelta(days=ELECTRONICS_DOA_DAYS)
        if not doa and age > timedelta(hours=DAMAGE_REPORT_HOURS):
            raise ToolError(ErrorCode.NOT_ALLOWED, f"Problems must be reported within {DAMAGE_REPORT_HOURS} hours of delivery; a regular return may still be possible.")
        if issue in ("damaged", "wrong_item") and not photo_urls:
            raise ToolError(ErrorCode.INVALID_INPUT, "Photos of the item and packaging are required; ask the customer to upload them.")
        return ctx.stage_action("create_replacement", {"order_id": order.order_id, "item_id": item.item_id, "reason": f"{issue}: {description[:200]}"},
                                f"ship a free replacement for {item.name} ({issue.replace('_', ' ')}) from {order.order_id}")

    return {
        "check_exchange_eligibility": make_tool(ctx, check_exchange_eligibility, "Check whether an item can be exchanged for another size/colour.", "order_db+policy"),
        "check_variant_stock": make_tool(ctx, check_variant_stock, "Stock for a specific size/colour of a SKU.", "catalog"),
        "request_exchange": make_tool(ctx, request_exchange, "Stage a size/colour exchange (customer must confirm).", "order_db"),
        "report_damaged_or_wrong_item": make_tool(ctx, report_damaged_or_wrong_item, "Stage a free replacement for a damaged, defective or wrong item (customer must confirm).", "order_db"),
    }
