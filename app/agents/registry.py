"""The 10 specialist agents: identity, routing description, tool allow-list and avatar defaults."""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.api import AvatarMood
from app.schemas.triage import Intent

ORDER_LOOKUP = ["get_order", "list_recent_orders"]


@dataclass(frozen=True)
class AgentSpec:
    id: str
    label: str  # frontend badge
    intent: Intent
    description: str  # used by the triage router
    tools: tuple[str, ...]
    default_mood: AvatarMood = AvatarMood.NEUTRAL
    priority: int = 50  # tie-break ordering when several intents are present (lower runs first)


AGENTS: dict[Intent, AgentSpec] = {
    s.intent: s
    for s in [
        AgentSpec("order_tracking", "Order Tracking", Intent.ORDER_TRACKING,
                  "where is my order, shipment status, tracking/AWB number, hub scans, ETA, delayed parcel",
                  (*ORDER_LOOKUP, "track_shipment", "search_policy"), priority=10),
        AgentSpec("order_delivery", "Delivery Support", Intent.ORDER_DELIVERY,
                  "missed/failed delivery, reschedule a delivery, change delivery address before dispatch, courier complaints",
                  (*ORDER_LOOKUP, "track_shipment", "get_delivery_slots", "reschedule_delivery", "list_saved_addresses",
                   "update_shipping_address", "raise_courier_escalation", "search_policy"), priority=20),
        AgentSpec("negative_review_escalation", "Customer Care", Intent.NEGATIVE_REVIEW_ESCALATION,
                  "angry or dissatisfied customer, complaint, bad review, wants compensation, wants a human, threats/legal/safety",
                  (*ORDER_LOOKUP, "track_shipment", "get_complaint_history", "offer_goodwill", "create_handoff_ticket",
                   "search_policy"), default_mood=AvatarMood.EMPATHETIC, priority=5),
        AgentSpec("order_cancellation", "Cancellations & Changes", Intent.ORDER_CANCELLATION,
                  "cancel an order or item before shipping, change quantity/size before shipping, split orders",
                  (*ORDER_LOOKUP, "cancel_order", "modify_order_item", "get_split_shipments", "search_policy"), priority=30),
        AgentSpec("refund_policy", "Returns & Refunds", Intent.REFUND_POLICY,
                  "return eligibility/window, start a return, refund status/timeline, refund to source vs store credit, return pickup",
                  (*ORDER_LOOKUP, "check_return_eligibility", "get_refund_status", "get_return_pickup", "request_return",
                   "search_policy"), priority=40),
        AgentSpec("exchange_damaged", "Exchanges & Replacements", Intent.EXCHANGE_DAMAGED,
                  "exchange size/colour, damaged, defective or wrong item received, replacement",
                  (*ORDER_LOOKUP, "check_exchange_eligibility", "check_variant_stock", "request_exchange",
                   "report_damaged_or_wrong_item", "search_policy"), default_mood=AvatarMood.APOLOGETIC, priority=35),
        AgentSpec("payment_billing", "Payments & Billing", Intent.PAYMENT_BILLING,
                  "payment failed but money debited, charged twice, GST/tax invoice, wallet or gift card balance",
                  (*ORDER_LOOKUP, "get_payment_status", "detect_duplicate_charge", "get_invoice", "get_wallet_balance",
                   "get_gift_card_balance", "search_policy"), priority=25),
        AgentSpec("product_catalog", "Product Expert", Intent.PRODUCT_CATALOG,
                  "product specs, availability/stock at a pincode, compatibility, size chart, which size fits",
                  ("get_product", "search_products", "check_stock", "get_size_chart", "recommend_size"), priority=60),
        AgentSpec("promo_loyalty", "Offers & Rewards", Intent.PROMO_LOYALTY,
                  "coupon not working, discount rules, loyalty points balance or redemption",
                  ("validate_coupon", "get_loyalty_balance", "redeem_points", "search_policy"), priority=60),
        AgentSpec("account_security", "Account & Security", Intent.ACCOUNT_SECURITY,
                  "cannot log in, OTP not received, saved addresses/profile, suspicious order or login, lock account",
                  (*ORDER_LOOKUP, "get_account_status", "resend_otp", "list_saved_addresses", "flag_suspicious_order",
                   "lock_account", "search_policy"), default_mood=AvatarMood.CONCERNED, priority=15),
    ]
}

MANAGER_BADGE = ("support_assistant", "Support Assistant")
HUMAN_BADGE = ("human_handoff", "Human Specialist")


def intent_catalog() -> str:
    return "\n".join(f"- {s.intent.value}: {s.description}" for s in AGENTS.values())


def by_id(agent_id: str) -> AgentSpec | None:
    return next((s for s in AGENTS.values() if s.id == agent_id), None)
