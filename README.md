# ResolveAI — Refund-Handling Agent

ResolveAI is a runnable prototype of a refund agent. It uses a LangGraph workflow to understand a request, collect order/policy/fraud information, decide whether to approve, reject, or escalate, and issue safe automatic refunds.

## Run it

```powershell
python -m pip install -r requirements.txt
uvicorn resolveai.main:app --reload
```

Open http://127.0.0.1:8000 for the approval dashboard. Run `python eval.py` for the evaluation set.

## Decision policy

- **Auto-approve:** verified order, within 30 days, amount at most $100, low fraud risk, and no dispute.
- **Auto-reject:** missing order, outside policy, or already refunded.
- **Human review:** high/unknown fraud risk, a dispute, amount above $100, or any conflicting signal.

The prototype keeps data in memory for easy demos. Production adapters should persist cases/audit records and require idempotency keys for refunds.

## AWS ECS deployment

The included `Dockerfile` runs the service on port 8000 and `/health` is available for container checks. The app defaults to `REFUND_PROVIDER=mock`, so the AWS demo does not need payment credentials.

## Intent model

The workflow now extracts an intent and confidence for every message, shows it in the dashboard, escalates ambiguous intents below 65%, suggests similar past cases, and exposes intent breakdowns through `/api/metrics`.

To use the Hugging Face model from the model card instead of the local fallback, set a token before starting the server:

```powershell
$env:HF_TOKEN = "hf_..."
$env:RESOLVEAI_HF_MODEL = "annebanne/distilbert-support-classifier"
uvicorn resolveai.main:app --reload
```

Without a token, the app uses a deterministic local classifier so the demo remains runnable offline. The intent model never issues a refund; policy, fraud, amount, and human-review rules still control the financial decision.

## Payment mode

The default is `REFUND_PROVIDER=mock`, which is the recommended mode for this demo. It uses the local order/refund store and does not need PAN, KYC, Shopify, Stripe, or Razorpay credentials. This lets you demonstrate the agent and dashboard safely.

When a verified payment account is available, switch to `shopify` or `stripe` in `.env`. Never put live secrets in source control.

## Shopify + Stripe

Copy `.env.example` to your secret environment and set the Shopify Admin API token. The app uses Shopify Admin GraphQL for order lookup. By default it also uses Shopify's `refundCreate` mutation so the order and refund stay consistent; set `REFUND_PROVIDER=stripe` to refund the payment intent directly through Stripe instead. Use test-mode credentials first.

Shopify apps need the appropriate order scopes (`read_orders`/`write_orders`, plus `read_all_orders` for older orders). Shopify's `refundCreate` mutation supports idempotency keys; the Stripe adapter sends an `Idempotency-Key` header so retries do not create a second refund.
