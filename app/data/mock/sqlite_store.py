"""SQLite-backed mock of the order DB, courier API, PSP, catalog, promo engine, CRM and ticketing.

One class implements every backend port so the demo is self-contained; production splits
these into separate adapters behind the same Protocols (app/data/interfaces.py).
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Callable

import aiosqlite

from app.data.mock.seed import build_seed
from app.schemas.handoff import PRIORITY_ETA_MINUTES, REASON_PRIORITY, HandoffReason, HandoffTicket
from app.schemas.tools import (
    AccountStatus,
    Balance,
    ComplaintHistory,
    CouponValidation,
    DeliverySlot,
    InvoiceLink,
    LoyaltyBalance,
    OrderItem,
    OrderStatus,
    OrderSummary,
    PaymentRecord,
    PickupStatus,
    ProductInfo,
    RefundStatus,
    SavedAddress,
    ScanEvent,
    ShipmentStatus,
    SizeChart,
    StockInfo,
)

SCHEMA = """
CREATE TABLE customers (customer_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE addresses (address_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE orders (order_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, status TEXT NOT NULL,
                     placed_at TEXT NOT NULL, delivered_at TEXT, payment_method TEXT NOT NULL,
                     address_id TEXT NOT NULL, city TEXT NOT NULL, items TEXT NOT NULL);
CREATE INDEX orders_customer ON orders(customer_id);
CREATE TABLE shipments (order_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE payments (payment_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE refunds (refund_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE pickups (pickup_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE products (sku TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE coupons (code TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE gift_cards (customer_id TEXT NOT NULL, last4 TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE tickets (ticket_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, queue TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE replacements (replacement_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, data TEXT NOT NULL);
"""

POINT_VALUE_INR = 0.25
RESHIP_SLOTS = ("10:00-14:00", "14:00-18:00", "18:00-21:00")


def _dumps(obj: Any) -> str:
    return json.dumps(obj, default=lambda o: o.isoformat() if isinstance(o, (date, datetime)) else str(o))


def _dt(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


def _d(v: str | None) -> date | None:
    return date.fromisoformat(v) if v else None


class MockCommerceStore:
    def __init__(self, db_path: str = ":memory:", now: Callable[[], datetime] | None = None):
        self._db_path = db_path
        self._now = now or datetime.now
        self._db: aiosqlite.Connection | None = None

    # ------------------------------------------------------------------ lifecycle
    async def connect(self, reseed: bool = True) -> "MockCommerceStore":
        self._db = await aiosqlite.connect(self._db_path)
        self._db.row_factory = aiosqlite.Row
        if reseed:
            await self._seed()
        return self

    async def close(self) -> None:
        if self._db:
            await self._db.close()

    @property
    def db(self) -> aiosqlite.Connection:
        assert self._db is not None, "store not connected"
        return self._db

    def today(self) -> date:
        return self._now().date()

    async def _seed(self) -> None:
        cur = await self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='orders'")
        if await cur.fetchone():
            await self.db.executescript(
                ";".join(f"DROP TABLE IF EXISTS {t}" for t in (
                    "customers", "addresses", "orders", "shipments", "payments", "refunds", "pickups",
                    "products", "coupons", "gift_cards", "tickets", "replacements")))
        await self.db.executescript(SCHEMA)
        s = build_seed(self._now())
        ins = self.db.executemany
        await ins("INSERT INTO customers VALUES (?,?)", [(c["customer_id"], _dumps(c)) for c in s["customers"]])
        await ins("INSERT INTO addresses VALUES (?,?,?)",
                  [(a["address_id"], a["customer_id"], _dumps(a)) for a in s["addresses"]])
        await ins("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?)", [
            (o["order_id"], o["customer_id"], o["status"], o["placed_at"].isoformat(),
             o["delivered_at"].isoformat() if o["delivered_at"] else None, o["payment_method"],
             o["address_id"], o["city"], _dumps(o["items"])) for o in s["orders"]])
        await ins("INSERT INTO shipments VALUES (?,?)", [
            (sh["order_id"], _dumps({**sh, "scans": [dict(at=a, hub=h, event=e) for a, h, e in sh["scans"]]}))
            for sh in s["shipments"]])
        await ins("INSERT INTO payments VALUES (?,?,?)", [(p["payment_id"], p["order_id"], _dumps(p)) for p in s["payments"]])
        await ins("INSERT INTO refunds VALUES (?,?,?)", [(r["refund_id"], r["order_id"], _dumps(r)) for r in s["refunds"]])
        await ins("INSERT INTO pickups VALUES (?,?,?)", [(p["pickup_id"], p["order_id"], _dumps(p)) for p in s["pickups"]])
        await ins("INSERT INTO products VALUES (?,?)", [(p["sku"], _dumps(p)) for p in s["products"]])
        await ins("INSERT INTO coupons VALUES (?,?)", [(c["code"], _dumps(c)) for c in s["coupons"]])
        await ins("INSERT INTO gift_cards VALUES (?,?,?)",
                  [(g["customer_id"], g["last4"], _dumps(g)) for g in s["gift_cards"]])
        await self.db.commit()

    async def _one(self, sql: str, *args: Any) -> aiosqlite.Row | None:
        cur = await self.db.execute(sql, args)
        return await cur.fetchone()

    async def _all(self, sql: str, *args: Any) -> list[aiosqlite.Row]:
        cur = await self.db.execute(sql, args)
        return list(await cur.fetchall())

    async def _customer(self, customer_id: str) -> dict:
        row = await self._one("SELECT data FROM customers WHERE customer_id=?", customer_id)
        if not row:
            raise KeyError(customer_id)
        return json.loads(row["data"])

    async def _save_customer(self, c: dict) -> None:
        await self.db.execute("UPDATE customers SET data=? WHERE customer_id=?", (_dumps(c), c["customer_id"]))
        await self.db.commit()

    # ------------------------------------------------------------------ OrderRepository
    def _order_from_row(self, row: aiosqlite.Row, shipment_count: int) -> OrderSummary:
        items = [OrderItem(**i) for i in json.loads(row["items"])]
        return OrderSummary(
            order_id=row["order_id"], status=OrderStatus(row["status"]), placed_at=_dt(row["placed_at"]),
            delivered_at=_dt(row["delivered_at"]), total_inr=round(sum(i.unit_price_inr * i.quantity for i in items), 2),
            payment_method=row["payment_method"], items=items, shipping_city=row["city"],
            shipment_count=shipment_count,
        )

    async def get_order(self, customer_id: str, order_id: str) -> OrderSummary | None:
        row = await self._one("SELECT * FROM orders WHERE order_id=? AND customer_id=?", order_id.upper().strip(), customer_id)
        if not row:
            return None
        n = await self._one("SELECT COUNT(*) AS n FROM shipments WHERE order_id=?", row["order_id"])
        return self._order_from_row(row, n["n"] if n else 0)

    async def list_recent_orders(self, customer_id: str, limit: int = 5) -> list[OrderSummary]:
        rows = await self._all("SELECT * FROM orders WHERE customer_id=? ORDER BY placed_at DESC LIMIT ?", customer_id, limit)
        return [self._order_from_row(r, 0) for r in rows]

    async def owner_of(self, order_id: str) -> str | None:
        row = await self._one("SELECT customer_id FROM orders WHERE order_id=?", order_id)
        return row["customer_id"] if row else None

    async def address_id_of(self, order_id: str) -> str | None:
        row = await self._one("SELECT address_id FROM orders WHERE order_id=?", order_id)
        return row["address_id"] if row else None

    async def set_order_status(self, order_id: str, status: str) -> None:
        await self.db.execute("UPDATE orders SET status=? WHERE order_id=?", (status, order_id))
        await self.db.commit()

    async def _update_items(self, order_id: str, fn: Callable[[list[dict]], list[dict]]) -> None:
        row = await self._one("SELECT items FROM orders WHERE order_id=?", order_id)
        items = fn(json.loads(row["items"]))
        await self.db.execute("UPDATE orders SET items=? WHERE order_id=?", (_dumps(items), order_id))
        await self.db.commit()

    async def set_item_status(self, order_id: str, item_id: str, status: str) -> None:
        await self._update_items(order_id, lambda items: [{**i, "status": status} if i["item_id"] == item_id else i for i in items])

    async def update_item(self, order_id: str, item_id: str, quantity: int | None, variant: str | None) -> None:
        def fn(items: list[dict]) -> list[dict]:
            out = []
            for i in items:
                if i["item_id"] == item_id:
                    i = {**i, **({"quantity": quantity} if quantity is not None else {}),
                         **({"variant": variant} if variant is not None else {})}
                out.append(i)
            return out
        await self._update_items(order_id, fn)

    async def set_shipping_address(self, order_id: str, address_id: str) -> None:
        a = await self._one("SELECT data FROM addresses WHERE address_id=?", address_id)
        city = json.loads(a["data"])["city"]
        await self.db.execute("UPDATE orders SET address_id=?, city=? WHERE order_id=?", (address_id, city, order_id))
        await self.db.commit()

    async def get_refund(self, customer_id: str, order_id: str) -> RefundStatus | None:
        if await self.owner_of(order_id) != customer_id:
            return None
        row = await self._one("SELECT data FROM refunds WHERE order_id=?", order_id)
        if not row:
            return None
        r = json.loads(row["data"])
        return RefundStatus(order_id=order_id, refund_id=r["refund_id"], amount_inr=r["amount"], method=r["method"],
                            status=r["status"], initiated_on=_d(r["initiated_on"]), expected_by=_d(r["expected_by"]))

    async def get_pickup(self, customer_id: str, order_id: str) -> PickupStatus | None:
        if await self.owner_of(order_id) != customer_id:
            return None
        row = await self._one("SELECT data FROM pickups WHERE order_id=?", order_id)
        if not row:
            return None
        p = json.loads(row["data"])
        return PickupStatus(order_id=order_id, pickup_id=p["pickup_id"], status=p["status"],
                            scheduled_for=_d(p["scheduled_for"]))

    async def create_return(self, order_id: str, item_id: str, refund_method: str) -> str:
        pickup_id = f"PCK-{uuid.uuid4().hex[:6].upper()}"
        await self.db.execute("INSERT INTO pickups VALUES (?,?,?)", (pickup_id, order_id, _dumps(dict(
            pickup_id=pickup_id, status="scheduled", scheduled_for=self.today() + timedelta(days=1),
            refund_method=refund_method, item_id=item_id))))
        await self.db.commit()
        await self.set_item_status(order_id, item_id, "return_requested")
        return pickup_id

    async def create_replacement(self, order_id: str, item_id: str, reason: str) -> str:
        rid = f"RPL-{uuid.uuid4().hex[:6].upper()}"
        await self.db.execute("INSERT INTO replacements VALUES (?,?,?)",
                              (rid, order_id, _dumps(dict(item_id=item_id, reason=reason))))
        await self.db.commit()
        await self.set_item_status(order_id, item_id, "replacement_requested")
        return rid

    # ------------------------------------------------------------------ CourierGateway
    async def get_shipment(self, order_id: str) -> ShipmentStatus | None:
        row = await self._one("SELECT data FROM shipments WHERE order_id=?", order_id)
        if not row:
            return None
        s = json.loads(row["data"])
        eta, orig = _d(s["eta"]), _d(s["original_eta"])
        return ShipmentStatus(
            order_id=order_id, awb=s["awb"], courier=s["courier"], status=s["status"], eta=eta, original_eta=orig,
            delayed=bool(orig and (eta is None or eta > orig) and s["status"] != "delivered"),
            scans=[ScanEvent(at=_dt(x["at"]), hub=x["hub"], event=x["event"]) for x in s["scans"]],
        )

    async def get_slots(self, order_id: str) -> list[DeliverySlot]:
        base = self.today()
        return [DeliverySlot(slot_id=f"SLOT-{(base + timedelta(days=dd)).strftime('%m%d')}-{k}",
                             day=base + timedelta(days=dd), window=w)
                for dd in (1, 2) for k, w in enumerate(RESHIP_SLOTS, start=1)]

    async def reschedule(self, order_id: str, slot_id: str) -> bool:
        slots = {s.slot_id: s for s in await self.get_slots(order_id)}
        if slot_id not in slots:
            return False
        row = await self._one("SELECT data FROM shipments WHERE order_id=?", order_id)
        s = json.loads(row["data"])
        s.update(status="reattempt_scheduled", eta=slots[slot_id].day.isoformat())
        await self.db.execute("UPDATE shipments SET data=? WHERE order_id=?", (_dumps(s), order_id))
        await self.db.commit()
        await self.set_order_status(order_id, "out_for_delivery")
        return True

    async def raise_escalation(self, order_id: str, issue: str) -> str:
        owner = await self.owner_of(order_id) or "unknown"
        return await self.create_queue_ticket(owner, "courier_escalations", issue, order_id)

    # ------------------------------------------------------------------ PaymentGateway
    async def get_payments(self, order_id: str) -> list[PaymentRecord]:
        rows = await self._all("SELECT data FROM payments WHERE order_id=?", order_id)
        out = []
        for r in rows:
            p = json.loads(r["data"])
            out.append(PaymentRecord(payment_id=p["payment_id"], order_id=order_id, amount_inr=p["amount"],
                                     method=p["method"], status=p["status"], at=_dt(p["at"])))
        return out

    async def get_invoice(self, order_id: str) -> InvoiceLink | None:
        row = await self._one("SELECT status FROM orders WHERE order_id=?", order_id)
        if not row or row["status"] in ("placed", "cancelled"):
            return None  # invoices are generated at dispatch
        return InvoiceLink(order_id=order_id, invoice_number=f"INV-{order_id[4:]}", gstin_on_invoice=False,
                           download_url=f"/account/orders/{order_id}/invoice")

    async def get_wallet(self, customer_id: str) -> Balance:
        c = await self._customer(customer_id)
        return Balance(kind="wallet", balance_inr=c["wallet"], expires_on=None)

    async def get_gift_card(self, customer_id: str, last4: str) -> Balance | None:
        row = await self._one("SELECT data FROM gift_cards WHERE customer_id=? AND last4=?", customer_id, last4)
        if not row:
            return None
        g = json.loads(row["data"])
        return Balance(kind="gift_card", balance_inr=g["balance"], expires_on=_d(g["expires_on"]))

    # ------------------------------------------------------------------ CatalogRepository
    def _product(self, p: dict) -> ProductInfo:
        return ProductInfo(sku=p["sku"], name=p["name"], category=p["category"], price_inr=p["price"],
                           specs=p["specs"], variants=p["variants"], rating=p["rating"], review_snippets=p["reviews"])

    async def _raw_product(self, sku: str) -> dict | None:
        row = await self._one("SELECT data FROM products WHERE sku=?", sku.upper().strip())
        return json.loads(row["data"]) if row else None

    async def get_product(self, sku: str) -> ProductInfo | None:
        p = await self._raw_product(sku)
        return self._product(p) if p else None

    async def search(self, query: str, category: str | None, max_price_inr: float | None) -> list[ProductInfo]:
        words = [w for w in query.lower().split() if len(w) > 2]
        out = []
        for r in await self._all("SELECT data FROM products"):
            p = json.loads(r["data"])
            hay = f"{p['name']} {p['category']} {' '.join(p['specs'].values())}".lower()
            if category and p["category"] != category.lower():
                continue
            if max_price_inr is not None and p["price"] > max_price_inr:
                continue
            if not words or any(w in hay for w in words):
                out.append(self._product(p))
        return out[:5]

    async def stock(self, sku: str, pincode: str) -> StockInfo | None:
        p = await self._raw_product(sku)
        if not p:
            return None
        total = sum(p["stock"].values())
        metro = pincode[:1] in {"1", "4", "5", "6", "7"}  # crude serviceability zone
        return StockInfo(sku=p["sku"], pincode=pincode, in_stock=total > 0, delivery_days=(2 if metro else 5) if total else None)

    async def variant_stock(self, sku: str, variant: str) -> int | None:
        p = await self._raw_product(sku)
        if not p:
            return None
        norm = {k.lower().replace(" ", ""): v for k, v in p["stock"].items()}
        return norm.get(variant.lower().replace(" ", ""))

    async def size_chart(self, sku: str) -> SizeChart | None:
        p = await self._raw_product(sku)
        if not p or not p["size_chart"]:
            return None
        return SizeChart(sku=p["sku"], unit=p["size_chart"]["unit"], rows=p["size_chart"]["rows"])

    # ------------------------------------------------------------------ PromoService
    async def validate_coupon(self, customer_id: str, code: str, cart_total_inr: float) -> CouponValidation:
        code = code.upper().strip()
        row = await self._one("SELECT data FROM coupons WHERE code=?", code)
        if not row:
            return CouponValidation(code=code, valid=False, discount_inr=0, reason="Coupon code does not exist.",
                                    min_cart_inr=None, expires_on=None)
        c = json.loads(row["data"])
        cust = await self._customer(customer_id)
        exp = _d(c["expires_on"])

        def bad(reason: str) -> CouponValidation:
            return CouponValidation(code=code, valid=False, discount_inr=0, reason=reason,
                                    min_cart_inr=c["min_cart"], expires_on=exp)

        if exp and exp < self.today():
            return bad("Coupon has expired.")
        if c["vip_only"] and not cust["is_vip"]:
            return bad("Coupon is reserved for Platinum members.")
        if c["first_order_only"] and not cust["is_first_order"]:
            return bad("Coupon is valid on first orders only.")
        if cart_total_inr < c["min_cart"]:
            return bad(f"Cart total is below the minimum of INR {c['min_cart']:.0f}.")
        disc = c["value"] if c["kind"] == "flat" else cart_total_inr * c["value"] / 100
        disc = round(min(disc, c["cap"]), 2)
        return CouponValidation(code=code, valid=True, discount_inr=disc, reason="Coupon applies.",
                                min_cart_inr=c["min_cart"], expires_on=exp)

    async def loyalty(self, customer_id: str) -> LoyaltyBalance:
        c = await self._customer(customer_id)
        return LoyaltyBalance(points=c["loyalty_points"], inr_value=round(c["loyalty_points"] * POINT_VALUE_INR, 2),
                              tier=c["tier"], expiring_points=c["expiring_points"], expiring_on=_d(c["expiring_on"]))

    async def redeem_points(self, customer_id: str, points: int) -> str:
        c = await self._customer(customer_id)
        if points <= 0 or points > c["loyalty_points"]:
            raise ValueError("insufficient points")
        c["loyalty_points"] -= points
        c["wallet"] = round(c["wallet"] + points * POINT_VALUE_INR, 2)
        await self._save_customer(c)
        return f"RDM-{uuid.uuid4().hex[:6].upper()}"

    # ------------------------------------------------------------------ AccountService
    async def status(self, customer_id: str) -> AccountStatus:
        c = await self._customer(customer_id)
        return AccountStatus(customer_id=customer_id, locked=bool(c["locked"]), two_factor_enabled=bool(c["two_factor"]),
                             last_login_at=_dt(c["last_login"]), failed_login_attempts_24h=c["failed_logins"],
                             email_masked=c["email_masked"], phone_masked=c["phone_masked"])

    async def addresses(self, customer_id: str) -> list[SavedAddress]:
        rows = await self._all("SELECT data FROM addresses WHERE customer_id=?", customer_id)
        return [SavedAddress(**{k: v for k, v in json.loads(r["data"]).items() if k != "customer_id"}) for r in rows]

    async def send_otp(self, customer_id: str, channel: str) -> tuple[bool, int, str]:
        c = await self._customer(customer_id)
        dest = c["phone_masked"] if channel == "sms" else c["email_masked"]
        return True, 60, dest

    async def lock(self, customer_id: str) -> None:
        c = await self._customer(customer_id)
        c["locked"] = 1
        await self._save_customer(c)

    async def complaint_history(self, customer_id: str) -> ComplaintHistory:
        c = await self._customer(customer_id)
        return ComplaintHistory(open_complaints=c["open_complaints"], complaints_last_90d=c["complaints_90d"],
                                is_vip=bool(c["is_vip"]), lifetime_value_inr=c["ltv"])

    async def is_vip(self, customer_id: str) -> bool:
        c = await self._customer(customer_id)
        return bool(c["is_vip"])

    async def credit_wallet(self, customer_id: str, amount: float) -> None:
        c = await self._customer(customer_id)
        c["wallet"] = round(c["wallet"] + amount, 2)
        await self._save_customer(c)

    # ------------------------------------------------------------------ TicketService
    async def create_ticket(self, customer_id: str, reason: HandoffReason, summary: str,
                            order_id: str | None = None) -> HandoffTicket:
        prio = REASON_PRIORITY[reason]
        queue = {"P1": "priority_human_support", "P2": "senior_support"}.get(prio.value, "human_support")
        t = HandoffTicket(ticket_id=f"HND-{uuid.uuid4().hex[:8].upper()}", customer_id=customer_id, reason=reason,
                          priority=prio, queue=queue, summary=summary[:1000], eta_minutes=PRIORITY_ETA_MINUTES[prio],
                          created_at=self._now())
        await self.db.execute("INSERT INTO tickets VALUES (?,?,?,?)",
                              (t.ticket_id, customer_id, queue, t.model_dump_json()))
        await self.db.commit()
        c = await self._customer(customer_id)
        c["open_complaints"] += 1
        await self._save_customer(c)
        return t

    async def create_queue_ticket(self, customer_id: str, queue: str, summary: str, order_id: str | None) -> str:
        tid = f"TKT-{uuid.uuid4().hex[:8].upper()}"
        await self.db.execute("INSERT INTO tickets VALUES (?,?,?,?)",
                              (tid, customer_id, queue, _dumps(dict(summary=summary[:1000], order_id=order_id))))
        await self.db.commit()
        return tid

    async def count_tickets(self, customer_id: str, queue: str | None = None) -> int:
        if queue:
            row = await self._one("SELECT COUNT(*) AS n FROM tickets WHERE customer_id=? AND queue=?", customer_id, queue)
        else:
            row = await self._one("SELECT COUNT(*) AS n FROM tickets WHERE customer_id=?", customer_id)
        return row["n"]
