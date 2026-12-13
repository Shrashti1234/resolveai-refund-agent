"""Optional Shopify Admin GraphQL + Stripe refund adapters.

The demo stays local unless the relevant environment variables are set. Remote
refunds are never attempted without explicit credentials and REFUND_PROVIDER.
"""
from __future__ import annotations

import json
import os
from urllib.parse import quote
from urllib.request import Request, urlopen


def configured() -> bool:
    return bool(os.getenv("SHOPIFY_SHOP_DOMAIN") and os.getenv("SHOPIFY_ADMIN_TOKEN"))


def _post_json(url: str, payload: dict, headers: dict[str, str]) -> dict:
    request = Request(url, data=json.dumps(payload).encode("utf-8"), headers={**headers, "Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=12) as response:
        return json.loads(response.read().decode("utf-8"))


def shopify_graphql(query: str, variables: dict) -> dict:
    domain = os.environ["SHOPIFY_SHOP_DOMAIN"].replace("https://", "").rstrip("/")
    version = os.getenv("SHOPIFY_API_VERSION", "2026-01")
    return _post_json(f"https://{domain}/admin/api/{version}/graphql.json", {"query": query, "variables": variables}, {"X-Shopify-Access-Token": os.environ["SHOPIFY_ADMIN_TOKEN"]})


def lookup_shopify_order(order_ref: str | None, customer_id: str | None = None) -> dict | None:
    if not configured() or not order_ref:
        return None
    query = """
    query FindOrder($query: String!) {
      orders(first: 1, query: $query) {
        nodes {
          id name displayFinancialStatus createdAt processedAt
          totalPriceSet { shopMoney { amount currencyCode } }
          refunds { id createdAt totalRefundedSet { shopMoney { amount currencyCode } } }
          transactions { id kind status gateway amountSet { shopMoney { amount currencyCode } } paymentId }
          customer { id }
        }
      }
    }
    """
    result = shopify_graphql(query, {"query": f"name:{order_ref}"})
    nodes = result.get("data", {}).get("orders", {}).get("nodes", [])
    if not nodes:
        return {"found": False, "reason": "Shopify order was not found."}
    raw = nodes[0]
    transactions = raw.get("transactions") or []
    successful = [t for t in transactions if t.get("status") == "SUCCESS"]
    amount = float((raw.get("totalPriceSet", {}).get("shopMoney", {}).get("amount") or 0))
    created = raw.get("processedAt") or raw.get("createdAt")
    return {
        "found": True,
        "platform": "shopify",
        "platform_order_id": raw["id"],
        "order_id": raw.get("name") or order_ref,
        "customer_id": (raw.get("customer") or {}).get("id") or customer_id,
        "amount": amount,
        "days_since_delivery": 0,
        "refunded": bool(raw.get("refunds")),
        "disputed": False,
        "gateway": successful[0].get("gateway") if successful else None,
        "stripe_payment_intent_id": successful[0].get("paymentId") if successful else None,
        "transactions": transactions,
        "refunds": raw.get("refunds") or [],
        "processed_at": created,
        "source": "shopify_admin_graphql",
    }


def refund_with_shopify(order: dict, amount: float, idempotency_key: str) -> dict:
    transaction = next((t for t in order.get("transactions", []) if t.get("status") == "SUCCESS"), None)
    if not transaction:
        return {"success": False, "reason": "Shopify has no successful payment transaction to refund."}
    mutation = """
    mutation Refund($input: RefundInput!, $key: String!) {
      refundCreate(input: $input) @idempotent(key: $key) {
        refund { id totalRefundedSet { shopMoney { amount currencyCode } } }
        userErrors { field message }
      }
    }
    """
    variables = {"key": idempotency_key, "input": {"orderId": order["platform_order_id"], "note": "ResolveAI refund", "transactions": [{"orderId": order["platform_order_id"], "gateway": transaction.get("gateway") or "", "kind": "REFUND", "amount": f"{amount:.2f}", "parentId": transaction["id"]}]}}
    result = shopify_graphql(mutation, variables)
    payload = result.get("data", {}).get("refundCreate", {})
    errors = payload.get("userErrors") or result.get("errors") or []
    if errors:
        return {"success": False, "reason": "; ".join(e.get("message", str(e)) for e in errors)}
    refund = payload.get("refund") or {}
    return {"success": True, "transaction_id": refund.get("id", "shopify_refund"), "amount": amount, "provider": "shopify"}


def refund_with_stripe(order: dict, amount: float, idempotency_key: str) -> dict:
    payment_id = order.get("stripe_payment_intent_id") or order.get("payment_intent_id")
    secret = os.getenv("STRIPE_SECRET_KEY")
    if not secret or not payment_id:
        return {"success": False, "reason": "Stripe secret or payment intent is missing."}
    body = f"payment_intent={quote(payment_id)}&amount={int(round(amount * 100))}"
    request = Request("https://api.stripe.com/v1/refunds", data=body.encode("utf-8"), headers={"Authorization": f"Bearer {secret}", "Idempotency-Key": idempotency_key, "Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    try:
        with urlopen(request, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
        return {"success": True, "transaction_id": result.get("id", "stripe_refund"), "amount": amount, "provider": "stripe", "status": result.get("status")}
    except Exception as exc:
        return {"success": False, "reason": f"Stripe refund failed: {exc}"}


def issue_remote_refund(order: dict, amount: float, idempotency_key: str) -> dict | None:
    provider = os.getenv("REFUND_PROVIDER", "mock").lower()
    if provider == "mock":
        return None
    if provider == "shopify" and not configured():
        return {"success": False, "reason": "Shopify credentials are not configured."}
    if provider == "stripe" and not os.getenv("STRIPE_SECRET_KEY"):
        return {"success": False, "reason": "Stripe credentials are not configured."}
    return refund_with_stripe(order, amount, idempotency_key) if provider == "stripe" else refund_with_shopify(order, amount, idempotency_key)
