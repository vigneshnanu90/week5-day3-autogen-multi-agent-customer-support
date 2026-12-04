"""Promo, Coupon & Loyalty tools."""

from typing import Annotated

from autogen_core.tools import FunctionTool

from app.schemas.tools import ActionResult, CouponValidation, ErrorCode, LoyaltyBalance
from app.tools.base import ToolContext, ToolError, make_tool
from app.tools.rules import MIN_REDEEM_POINTS


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    async def validate_coupon(code: Annotated[str, "Coupon code"], cart_total_inr: Annotated[float, "Current cart total in INR"]) -> CouponValidation:
        if not code.strip() or len(code) > 30:
            raise ToolError(ErrorCode.INVALID_INPUT, "Invalid coupon code format.")
        if cart_total_inr <= 0:
            raise ToolError(ErrorCode.INVALID_INPUT, "Cart total must be positive; ask the customer for it.")
        return await ctx.backends.promos.validate_coupon(ctx.customer_id, code, cart_total_inr)

    async def get_loyalty_balance() -> LoyaltyBalance:
        return await ctx.backends.promos.loyalty(ctx.customer_id)

    async def redeem_points(points: Annotated[int, "Points to convert to wallet credit"]) -> ActionResult:
        bal = await ctx.backends.promos.loyalty(ctx.customer_id)
        if points < MIN_REDEEM_POINTS:
            raise ToolError(ErrorCode.NOT_ALLOWED, f"Minimum redemption is {MIN_REDEEM_POINTS} points.")
        if points > bal.points:
            raise ToolError(ErrorCode.NOT_ALLOWED, f"Only {bal.points} points are available.")
        return ctx.stage_action("redeem_points", {"points": points},
                                f"convert {points} points into INR {points * bal.inr_value / max(bal.points, 1):.2f} wallet credit")

    return {
        "validate_coupon": make_tool(ctx, validate_coupon, "Check a coupon against the cart total; returns validity, discount and reason.", "promo_engine"),
        "get_loyalty_balance": make_tool(ctx, get_loyalty_balance, "Loyalty points, INR value, tier and expiring points.", "loyalty"),
        "redeem_points": make_tool(ctx, redeem_points, "Stage converting loyalty points to wallet credit (customer must confirm).", "loyalty"),
    }
