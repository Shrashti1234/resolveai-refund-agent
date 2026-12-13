from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class RefundRequest(BaseModel):
    customer_message: str = Field(min_length=3)
    order_id: str | None = None
    customer_id: str | None = None
    idempotency_key: str | None = None


class HumanDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reviewer: str = "human-reviewer"
    note: str = ""


class Case(BaseModel):
    id: str
    request: RefundRequest
    status: Literal["processing", "approved", "rejected", "escalated", "error"] = "processing"
    decision_reason: str = ""
    order: dict[str, Any] | None = None
    policy: dict[str, Any] | None = None
    fraud: dict[str, Any] | None = None
    intent: dict[str, Any] | None = None
    similar_cases: list[dict[str, Any]] = Field(default_factory=list)
    priority: Literal["critical", "high", "normal"] = "normal"
    sla_minutes: int = 240
    audit_log: list[dict[str, Any]] = Field(default_factory=list)
    trace: list[str] = Field(default_factory=list)
    estimated_cost_cents: int = 0
    created_at: str
    resolved_at: str | None = None
    reviewer: str | None = None
    review_note: str | None = None
