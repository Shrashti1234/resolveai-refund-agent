from __future__ import annotations

from threading import Lock
from uuid import uuid4
from .models import Case
import re


class InMemoryStore:
    def __init__(self):
        self._cases: dict[str, Case] = {}
        self._idempotency: dict[str, str] = {}
        self._lock = Lock()

    def create(self, request) -> Case:
        from datetime import datetime, timezone
        if request.idempotency_key and request.idempotency_key in self._idempotency:
            return self._cases[self._idempotency[request.idempotency_key]]
        case = Case(id=f"case_{uuid4().hex[:8]}", request=request, created_at=datetime.now(timezone.utc).isoformat())
        with self._lock:
            self._cases[case.id] = case
            if request.idempotency_key:
                self._idempotency[request.idempotency_key] = case.id
        return case

    def get(self, case_id: str) -> Case | None:
        return self._cases.get(case_id)

    def all(self) -> list[Case]:
        return list(self._cases.values())

    def save(self, case: Case) -> Case:
        with self._lock:
            self._cases[case.id] = case
        return case

    def event(self, case: Case, action: str, actor: str, details: str = "") -> Case:
        from datetime import datetime, timezone
        case.audit_log.append({"at": datetime.now(timezone.utc).isoformat(), "action": action, "actor": actor, "details": details})
        return self.save(case)

    def similar(self, case: Case, limit: int = 3) -> list[dict]:
        def words(value: str) -> set[str]:
            return set(re.findall(r"[a-z0-9]+", value.lower()))
        current = words(case.request.customer_message)
        scored = []
        for other in self.all():
            if other.id == case.id:
                continue
            candidate = words(other.request.customer_message)
            score = len(current & candidate) / max(1, len(current | candidate))
            if score >= 0.15:
                scored.append((score, {"case_id": other.id, "status": other.status, "intent": (other.intent or {}).get("label", "other"), "similarity": round(score, 2)}))
        return [item for _, item in sorted(scored, reverse=True, key=lambda pair: pair[0])[:limit]]
