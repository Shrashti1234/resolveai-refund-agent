from __future__ import annotations

from datetime import datetime, timezone
from typing import TypedDict, Any
from langgraph.graph import END, START, StateGraph
from .tools import fraud_check, issue_refund, lookup_order, search_refund_policy
from .intent import classify_intent


class RefundState(TypedDict, total=False):
    case_id: str
    request: dict[str, Any]
    order: dict[str, Any]
    policy: dict[str, Any]
    fraud: dict[str, Any]
    intent: dict[str, Any]
    outcome: str
    reason: str
    trace: list[str]
    cost_cents: int
    priority: str
    sla_minutes: int


def _trace(state, message, cost=1):
    return {"trace": [*state.get("trace", []), message], "cost_cents": state.get("cost_cents", 0) + cost}


def understand_problem(state: RefundState):
    request = state["request"]
    intent = classify_intent(request.get("customer_message", ""))
    return {**_trace(state, "Understood request and classified intent"), "request": request, "intent": intent}


def collect_info(state: RefundState):
    request = state["request"]
    return {**_trace(state, "Looked up order", 3), "order": lookup_order(request.get("order_id"), request.get("customer_id"))}


def check_policy(state: RefundState):
    order = state["order"]
    return {**_trace(state, "Checked refund policy and fraud risk", 5), "policy": search_refund_policy(order), "fraud": fraud_check(order, state["request"].get("customer_message", ""))}


def decide(state: RefundState):
    order, policy, fraud, intent = state["order"], state["policy"], state["fraud"], state["intent"]
    if not order.get("found"):
        outcome, reason = "rejected", "We could not verify a unique order."
    elif order.get("refunded") or not policy.get("eligible"):
        outcome, reason = "rejected", policy.get("reason", "Refund is not eligible.")
    elif intent.get("confidence", 0) < 0.65:
        outcome, reason = "escalated", "The request intent is ambiguous, so a human must review it."
    elif order.get("disputed") or fraud.get("risk") in {"high", "unknown"} or order.get("amount", 0) > 100:
        outcome, reason = "escalated", "A human must review the risk, dispute, or refund amount."
    else:
        result = issue_refund(order, state["request"].get("idempotency_key"))
        outcome = "approved" if result.get("success") else "escalated"
        reason = "Eligible low-risk refund issued automatically." if result.get("success") else "Refund tool could not safely complete."
    priority = "critical" if fraud.get("risk") == "high" else ("high" if order.get("amount", 0) > 100 or order.get("disputed") else "normal")
    sla_minutes = 15 if priority == "critical" else (60 if priority == "high" else 240)
    return {**_trace(state, f"Decision: {outcome}"), "outcome": outcome, "reason": reason, "intent": intent, "priority": priority, "sla_minutes": sla_minutes}


def build_graph():
    graph = StateGraph(RefundState)
    for name, fn in [("understand_problem", understand_problem), ("collect_info", collect_info), ("check_policy", check_policy), ("decide", decide)]:
        graph.add_node(name, fn)
    graph.add_edge(START, "understand_problem")
    graph.add_edge("understand_problem", "collect_info")
    graph.add_edge("collect_info", "check_policy")
    graph.add_edge("check_policy", "decide")
    graph.add_edge("decide", END)
    return graph.compile()


GRAPH = build_graph()


def run_refund(case):
    result = GRAPH.invoke({"case_id": case.id, "request": case.request.model_dump(), "trace": [], "cost_cents": 0}, config={"recursion_limit": 10})
    case.status = result["outcome"]
    case.decision_reason = result["reason"]
    case.order, case.policy, case.fraud, case.intent = result.get("order"), result.get("policy"), result.get("fraud"), result.get("intent")
    case.trace, case.estimated_cost_cents = result.get("trace", []), result.get("cost_cents", 0)
    case.priority, case.sla_minutes = result.get("priority", "normal"), result.get("sla_minutes", 240)
    if case.status != "escalated":
        case.resolved_at = datetime.now(timezone.utc).isoformat()
    return case
