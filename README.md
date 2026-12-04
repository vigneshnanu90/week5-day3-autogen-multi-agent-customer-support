# AutoGen Multi-Agent Customer Support

A FastAPI service that answers e-commerce support chats with AutoGen agents. The structure is:

- A **Manager (triage) agent** classifies each message.
- It routes the message to up to 3 of **10 specialist agents**.
- The specialists answer **only from tool results** (order DB, courier API, payments, catalog, policy RAG).
- The Manager merges their answers into one reply.
- Guardrails run around every turn.
- Each turn returns a structured payload for a Next.js frontend: agent badge, avatar mood, suggested actions and escalation status.

Stack: Python 3.11+, `autogen-agentchat` / `autogen-ext[openai]` 0.7, OpenAI models, Pydantic v2, FastAPI, SQLite mock backends.

## 1. Topology and routing

```mermaid
flowchart TD
    FE[Next.js chat] -->|POST /chat| API[FastAPI + auth]
    API --> ORCH[Orchestrator]
    ORCH --> G1[1. Pre-guard: normalise + injection scan]
    G1 -->|blocked| SAFE[Safe redirect reply]
    G1 --> G2[2. Hard escalation rules: threat / legal / chargeback / safety / repeat]
    G2 -->|hit| HUMAN[Human handoff ticket + templated reply]
    G2 --> TRI[3. Manager triage agent → TriageDecision]
    TRI -->|VIP / high-value / repeat / human asked| FORCE[Escalation agent forced first]
    TRI --> DISP[4. Sequential dispatch, max 3]
    FORCE --> DISP
    DISP --> A1[Order Tracking] & A2[Delivery] & A3[Returns & Refunds] & A4[Customer Care / Escalation]
    DISP --> A5[Cancellation & Changes] & A6[Exchange & Damaged] & A7[Payments & Billing]
    DISP --> A8[Product & Sizing] & A9[Promo & Loyalty] & A10[Account & Security]
    A1 & A2 & A3 & A4 & A5 & A6 & A7 & A8 & A9 & A10 --> LEDGER[(Per-turn fact ledger)]
    DISP --> COMP[5. Manager composer merges drafts]
    COMP --> G3[6. Post-guard: output filter + grounding check vs ledger]
    G3 -->|unverified facts| COMP
    G3 -->|still failing| HUMAN
    G3 --> PAY[7. ChatResponse payload]
```

- **Sequential, context-passing dispatch.** Each specialist sees the drafts of the specialists before it, so tracking runs before refunds and "delayed + refund" becomes one coherent reply. The order comes from triage; Customer Care goes first when severity is 2 or higher.
- **Why code-driven routing and not a free-form `SelectorGroupChat`:** the routing is deterministic, each step can be audited, guardrails run between steps, and LLMs don't chat with each other. Every reasoning and tool-calling step still runs in an AutoGen `AssistantAgent` with Pydantic structured output (`output_content_type`).
- **Writes are two-phase.** Tools only *stage* cancels, reschedules, returns, exchanges, replacements, redemptions, account locks and goodwill credits. The customer has to tap **Confirm**, and only then does `app/tools/actions.py` run the write. It re-checks preconditions first and builds the reply from a template, with no LLM involved.

## 2. Project layout

```
app/
  api/main.py            FastAPI: POST /chat, GET /health, auth stub (X-Customer-Id → replace with JWT)
  orchestrator.py        the 7-step pipeline above
  agents/
    registry.py          10 AgentSpecs: id, badge label, routing description, tool allow-list, default mood
    prompts/__init__.py  shared guardrail preamble, per-agent playbooks, triage + composer prompts
    factory.py           builds AssistantAgents (sub-agents, triage, composer) per request
  tools/
    base.py              ToolContext (server-bound customer_id), FactLedger, make_tool (envelope + strict schema)
    tracking.py delivery.py refunds.py escalation.py cancellation.py exchange.py
    billing.py catalog.py promo.py account.py policy.py     ← 40 tools
    actions.py           confirm-time executors for staged writes
    rules.py             business-rule constants mirrored from policies
  guardrails/
    injection.py         normalise, pattern scan, <untrusted_input> wrapping, review sanitising
    escalation_rules.py  deterministic pre/post-triage handoff triggers
    grounding.py         every ID / AWB / ₹ amount / date in the reply must come from the ledger
    output_filter.py     strips JSON, code, stack traces, internal names; PII redaction for logs
  schemas/               triage.py, agents.py, tools.py (tool contracts), api.py (frontend payload), handoff.py
  data/
    interfaces.py        Protocols for OrderRepository, CourierGateway, PaymentGateway, CatalogRepository,
                         PromoService, AccountService, TicketService, PolicyStore
    mock/                SQLite store + seed data, BM25 policy store
    policies/*.md        the policy corpus the agents retrieve from
  session.py             SessionState (history, unresolved count, pending actions), in-memory store
tests/                   68 tests, deterministic via ReplayChatCompletionClient (no API key)
```

## 3. Tool contracts

Every tool returns an envelope: `{ok, data | error_code + error_message, source, fetched_at}`. `error_code` is one of `not_found | not_allowed | invalid_input | upstream_unavailable`.

- The full typed contracts are in `app/schemas/tools.py`.
- Input schemas come from the typed function signatures. They are OpenAI **strict** tools, because structured output requires it.
- **`customer_id` is never a tool argument.** It is bound from the authenticated session, and every order lookup enforces ownership. Someone else's order gives the same `not_found` as a non-existent one.

| Agent | Tools (★ = staged, needs Confirm) |
|---|---|
| Order Tracking | `get_order`, `list_recent_orders`, `track_shipment` |
| Delivery | `get_delivery_slots`, `reschedule_delivery`★, `list_saved_addresses`, `update_shipping_address`★, `raise_courier_escalation` |
| Returns & Refunds | `check_return_eligibility`, `get_refund_status`, `get_return_pickup`, `request_return`★ |
| Customer Care / Escalation | `get_complaint_history`, `offer_goodwill`★ (store credit, capped by policy), `create_handoff_ticket` |
| Cancellation & Changes | `cancel_order`★, `modify_order_item`★, `get_split_shipments` |
| Exchange & Damaged | `check_exchange_eligibility`, `check_variant_stock`, `request_exchange`★, `report_damaged_or_wrong_item`★ |
| Payments & Billing | `get_payment_status`, `detect_duplicate_charge`, `get_invoice`, `get_wallet_balance`, `get_gift_card_balance` |
| Product & Sizing | `get_product` (reviews sanitised), `search_products`, `check_stock`, `get_size_chart`, `recommend_size` |
| Promo & Loyalty | `validate_coupon`, `get_loyalty_balance`, `redeem_points`★ |
| Account & Security | `get_account_status`, `resend_otp`, `list_saved_addresses`, `flag_suspicious_order`, `lock_account`★ |
| Shared | `search_policy(query, domain)` → cited `{doc_id, section, text, score}` |

To connect real systems, implement the Protocols in `app/data/interfaces.py` and wire them up in `app/data/backends.py`.

## 4. Frontend payload

`POST /chat` with header `X-Customer-Id` (an auth stub; see `current_customer` in `app/api/main.py`).

```jsonc
// request
{ "session_id": "S-…" | null, "message": "text", "action": null | { "label": "…", "action": "confirm", "payload": {"pending_action_id": "PA-…"} } }

// response
{
  "reply": "Your order ORD-100202 is at Bengaluru South Hub …",
  "active_agent": { "id": "order_tracking", "label": "Order Tracking" },     // badge; "human_handoff" when escalated
  "contributing_agents": ["order_tracking", "refund_policy"],
  "avatar_mood": "neutral | happy | empathetic | apologetic | thinking | concerned",
  "suggested_actions": [
    { "label": "Confirm cancellation", "action": "confirm", "payload": { "pending_action_id": "PA-…" } },
    { "label": "Track order", "action": "track_order", "payload": { "order_id": "ORD-100202" } }
  ],
  "escalated": false,
  "handoff": null | { "ticket_id": "HND-…", "queue": "senior_support", "eta_minutes": 15 },
  "session_id": "S-…",
  "turn_id": "T-…"
}
```

- **Action types:** `confirm`, `decline`, `track_order`, `view_order`, `start_return`, `download_invoice`, `view_product`, `apply_coupon`, `reset_password`, `talk_to_human`, `quick_reply`.
- **Handling clicks:** send the clicked action back as `action`. `quick_reply` sends `payload.text` as the next message.
- **Avatar mood rules:**
  - escalated → `concerned`
  - angry or frustrated customer → `empathetic`
  - a lookup failed → `apologetic`
  - everything went well → `happy`
  - otherwise → the agent's default mood
  - `thinking` is reserved for the frontend's loading state

## 5. Guardrails

| Rule | Enforcement |
|---|---|
| No fabricated IDs, amounts or policy exceptions | The shared preamble requires tools before stating facts. `grounding.py` checks every order, reference or AWB ID, ₹ amount and date against the turn's fact ledger. If a check fails, the reply is regenerated once. If it still fails, the customer gets a safe fallback and a human ticket. |
| Prompt injection | NFKC normalisation and zero-width stripping, then a weighted pattern scan. A strong hit blocks the message before any LLM call. A weak hit is flagged and the turn continues. User text, transcripts and specialist notes go inside `<untrusted_input>`, with delimiters defanged. Review text is sanitised in the tool. Each agent has its own tool allow-list. `customer_id` is bound by the server. Writes need a human click. |
| Clean customer prose | The output filter removes code fences, JSON, stack traces, SQL, internal agent and tool names, and markup tags, then trims to 1,200 chars. Logs redact emails, phone numbers, cards and OTPs. Tool exceptions reach the model only as `upstream_unavailable`. |
| Multi-intent | Up to 3 specialists run in sequence, each seeing earlier drafts. The composer merges them and may not add facts. |
| Immediate human handoff | Threats, legal, chargeback, safety and "talk to a human" trigger keyword rules before any LLM call. Repeat complaints trigger on open complaints plus a repeat cue, or on the 3rd unresolved negative turn. VIP customers or orders ≥ ₹25,000 with severity ≥ 2 force the escalation agent and a ticket. Sessions never open duplicate tickets. |

## 6. Run it

```bash
python -m venv .venv && .venv/Scripts/activate        # Windows (source .venv/bin/activate on macOS/Linux)
pip install -e ".[dev]"
cp .env.example .env                                   # set OPENAI_API_KEY; defaults: gpt-5-mini, reasoning effort "low"
pytest                                                 # 68 tests, no API key needed
uvicorn app.api.main:app --reload --port 8000
```

The service starts without an API key. Deterministic paths (handoffs, injection blocks, confirmations) still work, and LLM turns return a safe "trouble looking that up" reply.

### Demo requests (seeded customer `CUST-1001`)

```bash
chat() { curl -s localhost:8000/chat -H 'Content-Type: application/json' -H "X-Customer-Id: ${2:-CUST-1001}" -d "{\"message\": \"$1\"}"; echo; }
chat "Where is my order ORD-100202?"                                  # tracking: delayed in transit
chat "My headphones are late and where is my refund for ORD-100205?"  # multi-intent merge
chat "The delivery for ORD-100206 failed, can you send it tomorrow?"  # reschedule (staged → Confirm)
chat "Cancel ORD-100201 please"                                       # cancellation (staged → Confirm)
chat "Can I return the sneakers from ORD-100203?"                     # return eligibility
chat "I was charged twice for ORD-100207"                             # duplicate charge
chat "Will SNK-RUN fit me? My foot is 26.5 cm"                         # sizing
chat "Why doesn't coupon SUMMER25 work on my 3000 rupee cart?"        # coupon rules
chat "I didn't place order ORD-100207, someone hacked me"             # fraud flag + lock (staged)
chat "This is the worst service ever, 3 days late!!"                  # empathy + goodwill offer
chat "I'm going to consumer court over this"                          # immediate handoff, no LLM
chat "My laptop ORD-200301 arrived cracked, unacceptable" CUST-1002   # VIP / high-value escalation
```

## 7. Production notes

- **Auth:** replace the `X-Customer-Id` header stub with JWT verification in `current_customer`.
- **Sessions:** move `InMemorySessionStore` to Redis. Pending actions have a 15-minute TTL.
- **Backends:** use real adapters for the order DB, courier, PSP, CRM and ticketing. Swap `BM25PolicyStore` for a vector store with the same `search()` contract.
- **Observability:** each turn logs intents, agents, tool calls (ok/err), guardrail flags and token usage, with PII redacted.
- **Model names:** if you use a model AutoGen's table doesn't know, set `SUPPORT_ASSUME_MODEL_CAPABILITIES=true`.
