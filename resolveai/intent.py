"""Intent extraction with an optional Hugging Face classifier and safe fallback.

Set HF_TOKEN to enable the hosted Hugging Face model. The fallback keeps local demos
usable when no network/model credentials are available.
"""
from __future__ import annotations

import json
import os
import re
from urllib.request import Request, urlopen

MODEL = os.getenv("RESOLVEAI_HF_MODEL", "annebanne/distilbert-support-classifier")

INTENT_LABELS = {
    "get_refund": "refund_request",
    "check_refund_policy": "refund_policy",
    "return_request": "refund_request",
    "damaged_item": "damaged_item",
    "billing_dispute": "billing_dispute",
    "refund_not_showing_up": "refund_status",
    "cancel_order": "cancellation",
}


def _fallback(text: str) -> dict:
    value = text.lower()
    rules = [
        ("damaged_item", ["damaged", "broken", "defective", "wrong item"]),
        ("billing_dispute", ["do not recognize", "not recognize", "unauthorized", "charged twice", "dispute"]),
        ("refund_status", ["where is my refund", "refund status", "refund hasn't", "refund not"]),
        ("cancellation", ["cancel", "cancellation"]),
        ("refund_policy", ["eligible", "policy", "how long", "return window"]),
        ("refund_request", ["refund", "money back", "return"]),
    ]
    for label, terms in rules:
        if any(term in value for term in terms):
            return {"label": label, "confidence": 0.91, "source": "local_fallback"}
    return {"label": "other", "confidence": 0.42, "source": "local_fallback"}


def classify_intent(text: str) -> dict:
    token = os.getenv("HF_TOKEN")
    if token:
        try:
            payload = json.dumps({"inputs": text}).encode("utf-8")
            request = Request(
                f"https://api-inference.huggingface.co/models/{MODEL}",
                data=payload,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request, timeout=8) as response:
                result = json.loads(response.read().decode("utf-8"))
            rows = result[0] if result and isinstance(result[0], list) else result
            top = max(rows, key=lambda item: item.get("score", 0))
            raw = str(top.get("label", "other")).lower()
            normalized = INTENT_LABELS.get(raw, raw if raw in {"refund_request", "damaged_item", "billing_dispute", "refund_status", "cancellation", "refund_policy"} else "other")
            return {"label": normalized, "confidence": round(float(top.get("score", 0)), 3), "source": f"huggingface:{MODEL}"}
        except Exception:
            pass
    return _fallback(text)
