from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from .graph import run_refund
from .models import HumanDecision, RefundRequest
from .store import InMemoryStore
from .tools import issue_refund
import os

app = FastAPI(title="ResolveAI Refund Agent")
store = InMemoryStore()
INDEX = Path(__file__).with_name("static").joinpath("index.html")


@app.get("/health")
def health():
    return {"status": "ok", "payment_mode": os.getenv("REFUND_PROVIDER", "mock").lower()}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return INDEX.read_text(encoding="utf-8")


@app.post("/api/refunds")
def create_refund(request: RefundRequest):
    case = store.create(request)
    if case.audit_log:
        return case
    store.event(case, "case_created", "customer", "Refund request received")
    try:
        case = run_refund(case)
        case.similar_cases = store.similar(case)
        return store.event(case, "agent_decision", "resolveai", case.decision_reason)
    except Exception as exc:
        case.status, case.decision_reason = "error", str(exc)
        return store.event(case, "agent_error", "resolveai", str(exc))


@app.post("/api/demo")
def load_demo_cases():
    """Load a small mixed queue so the dashboard can be explored immediately."""
    samples = [
        RefundRequest(order_id="ORD-1001", customer_message="The item arrived damaged. Please refund it."),
        RefundRequest(order_id="ORD-1002", customer_message="I want a refund for this order."),
        RefundRequest(order_id="ORD-1004", customer_message="Please refund this order; I do not recognize the payment."),
        RefundRequest(order_id="ORD-1003", customer_message="Can I still get a refund for this purchase?"),
    ]
    results = []
    for request in samples:
        case = store.create(request)
        store.event(case, "case_created", "demo", "Sample case loaded")
        case = run_refund(case)
        case.similar_cases = store.similar(case)
        results.append(store.event(case, "agent_decision", "resolveai", case.decision_reason))
    return results


@app.get("/api/cases")
def list_cases():
    return store.all()


@app.get("/api/cases/{case_id}")
def get_case(case_id: str):
    case = store.get(case_id)
    if not case:
        raise HTTPException(404, "Case not found")
    return case


@app.get("/api/cases/{case_id}/audit")
def case_audit(case_id: str):
    case = store.get(case_id)
    if not case:
        raise HTTPException(404, "Case not found")
    return {"case_id": case.id, "events": case.audit_log}


@app.post("/api/cases/{case_id}/decision")
def decide_case(case_id: str, decision: HumanDecision):
    case = store.get(case_id)
    if not case or case.status != "escalated":
        raise HTTPException(404, "Escalated case not found")
    case.reviewer, case.review_note = decision.reviewer, decision.note
    if decision.decision == "approve":
        result = issue_refund(case.order or {}, case.request.idempotency_key or case.id)
        if not result.get("success"):
            raise HTTPException(409, result.get("reason", "Refund failed"))
        case.status, case.decision_reason = "approved", "Approved by human reviewer."
    else:
        case.status, case.decision_reason = "rejected", "Rejected by human reviewer."
    case.resolved_at = datetime.now(timezone.utc).isoformat()
    return store.event(case, f"human_{decision.decision}", decision.reviewer, decision.note or "No note provided")


@app.get("/api/metrics")
def metrics():
    cases = store.all()
    escalated = [c for c in cases if c.status == "escalated" or c.reviewer]
    auto_solved = [c for c in cases if c.status == "approved" and not c.reviewer]
    return {
        "total_cases": len(cases),
        "solved_without_human_pct": round(len(auto_solved) / len(cases) * 100, 1) if cases else 0,
        "escalation_rate_pct": round(len(escalated) / len(cases) * 100, 1) if cases else 0,
        "average_cost_cents": round(sum(c.estimated_cost_cents for c in cases) / len(cases), 1) if cases else 0,
        "intent_breakdown": {label: sum(1 for c in cases if (c.intent or {}).get("label") == label) for label in sorted({(c.intent or {}).get("label", "other") for c in cases})},
        "intent_resolution": {label: round(sum(1 for c in cases if (c.intent or {}).get("label") == label and c.status == "approved") / max(1, sum(1 for c in cases if (c.intent or {}).get("label") == label)) * 100, 1) for label in sorted({(c.intent or {}).get("label", "other") for c in cases})},
        "priority_breakdown": {priority: sum(1 for c in cases if c.priority == priority) for priority in ("critical", "high", "normal")},
        "audit_events": sum(len(c.audit_log) for c in cases),
        "payment_mode": os.getenv("REFUND_PROVIDER", "mock").lower(),
        "note": "Escalation quality is measured by the labeled evaluation set in eval.py; this live view reports operational rates.",
    }
