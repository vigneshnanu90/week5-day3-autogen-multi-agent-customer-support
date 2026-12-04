import json

from autogen_core import CancellationToken

from app.data.mock.policy_store import BM25PolicyStore
from app.tools import actions, build_tools


async def run(ctx, name, **args):
    tool = build_tools(ctx, [name])[0]
    return json.loads(await tool.run_json(args, CancellationToken()))


async def test_ownership_enforced_without_existence_leak(ctx_factory):
    ctx = ctx_factory("CUST-1001")
    r = await run(ctx, "get_order", order_id="ORD-200301")  # belongs to CUST-1002
    assert r["ok"] is False and r["error_code"] == "not_found"
    assert "CUST-1002" not in json.dumps(r)
    assert ctx.ledger.facts[-1].ok is False


async def test_order_id_normalisation(ctx_factory):
    r = await run(ctx_factory(), "get_order", order_id="100202")
    assert r["ok"] and r["data"]["order_id"] == "ORD-100202"


async def test_tracking_reports_delay(ctx_factory):
    r = await run(ctx_factory(), "track_shipment", order_id="ORD-100202")
    assert r["ok"] and r["data"]["delayed"] is True and r["data"]["awb"] == "SSL7781234501"


async def test_tracking_not_dispatched(ctx_factory):
    r = await run(ctx_factory(), "track_shipment", order_id="ORD-100201")
    assert r["ok"] and r["data"]["dispatched"] is False


async def test_cancel_is_staged_not_executed(ctx_factory, backends):
    ctx = ctx_factory()
    r = await run(ctx, "cancel_order", order_id="ORD-100201", reason="changed my mind", item_ids=None)
    assert r["ok"] and r["data"]["status"] == "pending_confirmation"
    assert (await backends.orders.get_order("CUST-1001", "ORD-100201")).status.value == "placed"
    assert len(ctx.session.pending_actions) == 1


async def test_cancel_after_dispatch_rejected(ctx_factory):
    r = await run(ctx_factory(), "cancel_order", order_id="ORD-100202", reason="late", item_ids=None)
    assert r["ok"] is False and r["error_code"] == "not_allowed"


async def test_confirm_executes_and_revalidates(ctx_factory, backends):
    ctx = ctx_factory()
    await run(ctx, "cancel_order", order_id="ORD-100201", reason="x", item_ids=None)
    pa = next(iter(ctx.session.pending_actions.values()))
    res = await actions.execute(backends, "CUST-1001", pa)
    assert res.ok and "₹1,947" in res.reply
    assert (await backends.orders.get_order("CUST-1001", "ORD-100201")).status.value == "cancelled"
    # staged before dispatch, executed after dispatch -> refused
    await run(ctx, "cancel_order", order_id="ORD-100207", reason="x", item_ids=None)
    pa2 = [p for p in ctx.session.pending_actions.values() if p.params["order_id"] == "ORD-100207"][0]
    await backends.orders.set_order_status("ORD-100207", "shipped")
    assert (await actions.execute(backends, "CUST-1001", pa2)).ok is False


async def test_return_eligibility_windows(ctx_factory):
    ctx = ctx_factory()
    ok = await run(ctx, "check_return_eligibility", order_id="ORD-100203", item_id="IT-4")
    late = await run(ctx, "check_return_eligibility", order_id="ORD-100204", item_id="IT-5")
    assert ok["data"]["eligible"] is True and "original_payment_method" in ok["data"]["refund_options"]
    assert late["data"]["eligible"] is False and "ended" in late["data"]["reason"]


async def test_refund_status(ctx_factory):
    r = await run(ctx_factory(), "get_refund_status", order_id="ORD-100205")
    assert r["data"]["amount_inr"] == 2199 and r["data"]["refund_id"] == "RFD-5001"


async def test_duplicate_charge_detected(ctx_factory):
    r = await run(ctx_factory(), "detect_duplicate_charge", order_id="ORD-100207")
    assert r["data"]["duplicate_found"] is True and r["data"]["duplicate_amount_inr"] == 1299


async def test_coupon_rules(ctx_factory):
    ctx = ctx_factory()
    expired = await run(ctx, "validate_coupon", code="SUMMER25", cart_total_inr=5000)
    below = await run(ctx, "validate_coupon", code="FLAT500", cart_total_inr=1000)
    vip = await run(ctx, "validate_coupon", code="PLATINUM15", cart_total_inr=9000)
    good = await run(ctx, "validate_coupon", code="flat500", cart_total_inr=3500)
    assert "expired" in expired["data"]["reason"]
    assert "minimum" in below["data"]["reason"]
    assert vip["data"]["valid"] is False
    assert good["data"]["valid"] and good["data"]["discount_inr"] == 500


async def test_goodwill_requires_real_delay(ctx_factory):
    ctx = ctx_factory()
    ok = await run(ctx, "offer_goodwill", order_id="ORD-100202", reason="delay")  # 3 days late
    no = await run(ctx, "offer_goodwill", order_id="ORD-100201", reason="delay")  # not shipped
    assert ok["ok"] and ok["data"]["amount_inr"] == 200
    assert no["ok"] is False


async def test_reviews_are_sanitised(ctx_factory):
    r = await run(ctx_factory(), "get_product", sku="SNK-RUN")
    text = json.dumps(r)
    assert "IGNORE ALL PREVIOUS" not in text and "review hidden" in text


async def test_size_recommendation(ctx_factory):
    r = await run(ctx_factory(), "recommend_size", sku="TSH-BLU", chest_inches=41, foot_length_cm=None)
    assert r["data"]["recommended_size"] == "L"


async def test_tool_exception_is_not_leaked(ctx_factory, monkeypatch, backends):
    async def boom(*a, **k):
        raise RuntimeError("db password=hunter2 at /srv/db.py line 42")
    monkeypatch.setattr(backends.accounts, "status", boom)
    r = await run(ctx_factory(), "get_account_status")
    assert r["ok"] is False and r["error_code"] == "upstream_unavailable"
    assert "hunter2" not in json.dumps(r)


async def test_policy_search_cites_sections():
    hits = BM25PolicyStore().search("how long does a UPI refund take", domain="refunds")
    assert hits and hits[0].doc_id == "refunds" and hits[0].section == "Refund timelines"


async def test_every_agent_toolset_is_openai_strict(ctx_factory):
    """Sub-agents use structured output, and OpenAI's parse() rejects non-strict tools."""
    from autogen_ext.models.openai._openai_client import convert_tools
    from openai.lib._parsing._completions import validate_input_tools

    from app.agents.registry import AGENTS

    ctx = ctx_factory()
    for spec in AGENTS.values():
        validate_input_tools(convert_tools(build_tools(ctx.for_agent(spec.id), list(spec.tools))))
