"""Tool contracts: the typed outputs every e-commerce backend adapter must return.

Inputs are the typed function signatures in app/tools/*.py (AutoGen derives the JSON schema
from them). The authenticated customer_id is never a tool input: it is bound server-side.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorCode(str, Enum):
    NOT_FOUND = "not_found"  # also returned for orders owned by another customer (no existence leak)
    NOT_ALLOWED = "not_allowed"  # business rule forbids it (e.g. already shipped)
    INVALID_INPUT = "invalid_input"
    UPSTREAM_UNAVAILABLE = "upstream_unavailable"


class Envelope(BaseModel, Generic[T]):
    """Uniform wrapper for every tool result."""

    ok: bool
    data: T | None = None
    error_code: ErrorCode | None = None
    error_message: str | None = None
    source: str
    fetched_at: datetime


# ---------- Orders / tracking ----------
class OrderStatus(str, Enum):
    PLACED = "placed"
    PACKED = "packed"
    SHIPPED = "shipped"
    IN_TRANSIT = "in_transit"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERY_FAILED = "delivery_failed"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    RETURN_REQUESTED = "return_requested"
    RETURNED = "returned"

    @property
    def dispatched(self) -> bool:
        return self not in (OrderStatus.PLACED, OrderStatus.PACKED, OrderStatus.CANCELLED)


class OrderItem(BaseModel):
    item_id: str
    sku: str
    name: str
    variant: str | None
    quantity: int
    unit_price_inr: float
    category: str
    status: str


class OrderSummary(BaseModel):
    order_id: str
    status: OrderStatus
    placed_at: datetime
    delivered_at: datetime | None
    total_inr: float
    payment_method: str
    items: list[OrderItem]
    shipping_city: str
    shipment_count: int


class ScanEvent(BaseModel):
    at: datetime
    hub: str
    event: str


class ShipmentStatus(BaseModel):
    order_id: str
    awb: str
    courier: str
    status: str
    eta: date | None
    original_eta: date | None
    delayed: bool
    scans: list[ScanEvent]


# ---------- Delivery ----------
class DeliverySlot(BaseModel):
    slot_id: str
    day: date
    window: str


class SlotList(BaseModel):
    order_id: str
    slots: list[DeliverySlot]


class SavedAddress(BaseModel):
    address_id: str
    label: str
    city: str
    pincode: str
    line_masked: str  # never expose full street address to the LLM


class ActionResult(BaseModel):
    """Result of a write tool. Writes are staged first and only run after the customer confirms."""

    action: str
    status: str = Field(description="'pending_confirmation' | 'done' | 'rejected'")
    message: str
    pending_action_id: str | None = None
    reference_id: str | None = None


class TicketRef(BaseModel):
    ticket_id: str
    queue: str
    eta_hours: int


# ---------- Returns / refunds ----------
class ReturnEligibility(BaseModel):
    order_id: str
    item_id: str
    eligible: bool
    window_days: int
    window_ends: date | None
    reason: str
    refund_options: list[str]


class RefundStatus(BaseModel):
    order_id: str
    refund_id: str
    amount_inr: float
    method: str
    status: str
    initiated_on: date
    expected_by: date


class PickupStatus(BaseModel):
    order_id: str
    pickup_id: str
    status: str
    scheduled_for: date | None


# ---------- Escalation ----------
class ComplaintHistory(BaseModel):
    open_complaints: int
    complaints_last_90d: int
    is_vip: bool
    lifetime_value_inr: float


class GoodwillOffer(BaseModel):
    order_id: str
    offer_type: str
    amount_inr: float
    pending_action_id: str
    note: str


# ---------- Cancellation / modification ----------
class SplitInfo(BaseModel):
    order_id: str
    shipments: list[dict[str, Any]]


# ---------- Exchange ----------
class ExchangeEligibility(BaseModel):
    order_id: str
    item_id: str
    eligible: bool
    window_ends: date | None
    reason: str


class VariantStock(BaseModel):
    sku: str
    variant: str
    in_stock: bool
    quantity: int


# ---------- Payments ----------
class PaymentRecord(BaseModel):
    payment_id: str
    order_id: str
    amount_inr: float
    method: str
    status: str
    at: datetime


class DuplicateChargeCheck(BaseModel):
    order_id: str
    duplicate_found: bool
    duplicate_amount_inr: float
    auto_reversal_expected_by: date | None


class InvoiceLink(BaseModel):
    order_id: str
    invoice_number: str
    gstin_on_invoice: bool
    download_url: str


class Balance(BaseModel):
    kind: str
    balance_inr: float
    expires_on: date | None


# ---------- Catalog ----------
class ProductInfo(BaseModel):
    sku: str
    name: str
    category: str
    price_inr: float
    specs: dict[str, str]
    variants: list[str]
    rating: float
    review_snippets: list[str] = Field(description="Customer-written, untrusted, sanitized.")


class StockInfo(BaseModel):
    sku: str
    pincode: str
    in_stock: bool
    delivery_days: int | None


class SizeChart(BaseModel):
    sku: str
    unit: str
    rows: list[dict[str, str]]


class SizeRecommendation(BaseModel):
    sku: str
    recommended_size: str | None
    confidence: str
    note: str


# ---------- Promo / loyalty ----------
class CouponValidation(BaseModel):
    code: str
    valid: bool
    discount_inr: float
    reason: str
    min_cart_inr: float | None
    expires_on: date | None


class LoyaltyBalance(BaseModel):
    points: int
    inr_value: float
    tier: str
    expiring_points: int
    expiring_on: date | None


# ---------- Account ----------
class AccountStatus(BaseModel):
    customer_id: str
    locked: bool
    two_factor_enabled: bool
    last_login_at: datetime | None
    failed_login_attempts_24h: int
    email_masked: str
    phone_masked: str


class OtpResult(BaseModel):
    channel: str
    sent: bool
    retry_after_seconds: int
    destination_masked: str


# ---------- Policy RAG ----------
class PolicyHit(BaseModel):
    doc_id: str
    section: str
    text: str
    score: float
