"""Product Catalog & Sizing tools. Review text is third-party content and is sanitised."""

import re
from typing import Annotated, Literal

from autogen_core.tools import FunctionTool

from app.guardrails.injection import sanitize_third_party
from app.schemas.tools import ErrorCode, ProductInfo, SizeChart, SizeRecommendation, StockInfo
from app.tools.base import ToolContext, ToolError, make_tool

Category = Literal["apparel", "footwear", "electronics", "home", "accessories"]


def _range(v: str) -> tuple[float, float]:
    parts = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
    return (parts[0], parts[-1]) if parts else (0.0, 0.0)


def build(ctx: ToolContext) -> dict[str, FunctionTool]:
    def clean(p: ProductInfo) -> ProductInfo:
        return p.model_copy(update={"review_snippets": [sanitize_third_party(r) for r in p.review_snippets[:3]]})

    async def get_product(sku: Annotated[str, "Product SKU, e.g. SNK-RUN"]) -> ProductInfo:
        p = await ctx.backends.catalog.get_product(sku)
        if p is None:
            raise ToolError(ErrorCode.NOT_FOUND, f"No product with SKU {sku}.")
        return clean(p)

    async def search_products(
        query: Annotated[str, "What the customer is looking for"],
        category: Annotated[Category | None, "Optional category filter"],
        max_price_inr: Annotated[float | None, "Optional price ceiling"],
    ) -> list[ProductInfo]:
        return [clean(p) for p in await ctx.backends.catalog.search(query[:100], category, max_price_inr)]

    async def check_stock(sku: Annotated[str, "Product SKU"], pincode: Annotated[str, "6-digit delivery pincode"]) -> StockInfo:
        if not (pincode.isdigit() and len(pincode) == 6):
            raise ToolError(ErrorCode.INVALID_INPUT, "Pincode must be 6 digits.")
        s = await ctx.backends.catalog.stock(sku, pincode)
        if s is None:
            raise ToolError(ErrorCode.NOT_FOUND, f"No product with SKU {sku}.")
        return s

    async def get_size_chart(sku: Annotated[str, "Product SKU"]) -> SizeChart:
        c = await ctx.backends.catalog.size_chart(sku)
        if c is None:
            raise ToolError(ErrorCode.NOT_FOUND, "No size chart for this product.")
        return c

    async def recommend_size(
        sku: Annotated[str, "Product SKU"],
        chest_inches: Annotated[float | None, "Chest measurement in inches (apparel)"],
        foot_length_cm: Annotated[float | None, "Foot length in cm (footwear)"],
    ) -> SizeRecommendation:
        chart = await ctx.backends.catalog.size_chart(sku)
        if chart is None:
            raise ToolError(ErrorCode.NOT_FOUND, "No size chart for this product.")
        if chest_inches is not None and all("chest" in r for r in chart.rows):
            for r in chart.rows:
                lo, hi = _range(r["chest"])
                if lo <= chest_inches <= hi:
                    return SizeRecommendation(sku=chart.sku, recommended_size=r["size"], confidence="high",
                                              note=f"Chest {chest_inches} in falls in the {r['size']} range ({r['chest']} in).")
            return SizeRecommendation(sku=chart.sku, recommended_size=None, confidence="low", note="Measurement is outside the size chart.")
        if foot_length_cm is not None and all("foot" in r for r in chart.rows):
            fit = next((r for r in chart.rows if foot_length_cm <= float(r["foot"])), None)
            if fit:
                return SizeRecommendation(sku=chart.sku, recommended_size=fit["size"], confidence="medium",
                                          note=f"Smallest size whose foot length ({fit['foot']} cm) fits {foot_length_cm} cm.")
            return SizeRecommendation(sku=chart.sku, recommended_size=None, confidence="low", note="Foot length is above the largest size.")
        raise ToolError(ErrorCode.INVALID_INPUT, "Provide chest_inches for apparel or foot_length_cm for footwear.")

    return {
        "get_product": make_tool(ctx, get_product, "Product specs, variants, price, rating and sanitised review snippets.", "catalog"),
        "search_products": make_tool(ctx, search_products, "Search the catalog by keywords with optional filters.", "catalog"),
        "check_stock": make_tool(ctx, check_stock, "Stock and delivery estimate for a SKU at a pincode.", "inventory"),
        "get_size_chart": make_tool(ctx, get_size_chart, "Size chart for apparel/footwear.", "catalog"),
        "recommend_size": make_tool(ctx, recommend_size, "Recommend a size from customer measurements using the size chart.", "catalog"),
    }
