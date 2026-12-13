from __future__ import annotations

from .integrations import issue_remote_refund, lookup_shopify_order

ORDERS: dict[str, dict] = {
    "ORD-1001": {"order_id": "ORD-1001", "customer_id": "C-1", "amount": 49.99, "days_since_delivery": 3, "refunded": False, "disputed": False},
    "ORD-1002": {"order_id": "ORD-1002", "customer_id": "C-2", "amount": 249.00, "days_since_delivery": 4, "refunded": False, "disputed": False},
    "ORD-1003": {"order_id": "ORD-1003", "customer_id": "C-3", "amount": 79.00, "days_since_delivery": 45, "refunded": False, "disputed": False},
    "ORD-1004": {"order_id": "ORD-1004", "customer_id": "C-4", "amount": 39.00, "days_since_delivery": 2, "refunded": False, "disputed": True},
    "ORD-1005": {"order_id": "ORD-1005", "customer_id": "C-5", "amount": 29.00, "days_since_delivery": 2, "refunded": True, "disputed": False},
}


def lookup_order(order_id: str | None, customer_id: str | None = None) -> dict:
    remote = lookup_shopify_order(order_id, customer_id)
    if remote is not None:
        return remote
    if order_id and order_id in ORDERS:
        return {**ORDERS[order_id], "found": True}
    matches = [o for o in ORDERS.values() if customer_id and o["customer_id"] == customer_id]
    return {**matches[0], "found": True} if len(matches) == 1 else {"found": False, "reason": "Order could not be uniquely identified."}


def search_refund_policy(order: dict) -> dict:
    if not order.get("found"):
        return {"eligible": False, "window_days": 30, "reason": "No verified order.", "source": "Refund Policy v3.2 · §2.1"}
    if order.get("refunded"):
        return {"eligible": False, "window_days": 30, "reason": "Order has already been refunded.", "source": "Refund Policy v3.2 · §5.2"}
    eligible = order.get("days_since_delivery", 999) <= 30
    return {"eligible": eligible, "window_days": 30, "reason": "Within 30-day policy." if eligible else "Outside the 30-day refund window.", "source": "Refund Policy v3.2 · §3.1"}


def fraud_check(order: dict, request_text: str) -> dict:
    if not order.get("found"):
        return {"risk": "unknown", "score": 0.5, "reason": "Cannot score an unverified order."}
    score = 0.85 if order.get("disputed") else (0.2 if order.get("amount", 0) <= 100 else 0.45)
    return {"risk": "high" if score >= 0.7 else ("medium" if score >= 0.35 else "low"), "score": score, "reason": "Existing dispute." if order.get("disputed") else "No fraud indicators in demo data."}


def issue_refund(order: dict, idempotency_key: str | None = None) -> dict:
    if not order.get("found") or order.get("refunded") or order.get("refund_transaction_id"):
        return {"success": False, "reason": "Refund cannot be issued for this order."}
    order_id = order["order_id"]
    remote = issue_remote_refund(order, order["amount"], idempotency_key or f"resolveai-{order_id}")
    if remote is not None:
        return remote
    transaction_id = f"rf_{order_id.lower()}"
    ORDERS[order_id]["refunded"] = True
    ORDERS[order_id]["refund_transaction_id"] = transaction_id
    return {"success": True, "order_id": order_id, "amount": order["amount"], "transaction_id": transaction_id}
