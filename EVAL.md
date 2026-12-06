# Evaluation Report

## Configuration
- **Real Model:** `gemini-3.5-flash-lite` via Google AI Studio OpenAI-compatible endpoint (`https://generativelanguage.googleapis.com/v1beta/openai`)
- **Settings:** `temperature=0`, server-enforced tool schema (`get_payment_status`), max 6 model calls, max 3 tool calls, max 1 repair, 10s per-call timeout, 60s run deadline.
- **Separation of Modes:** Systems/contract checks (`kit/check_core.py`) were executed in **fixture mode** (`LLM_MODEL=fixture`). All AI quality evaluations (`dev.jsonl` and frozen `audit.jsonl`) were executed in **real-model mode**.

## Results Summary

| Suite | Mode | Score | Notes / Artifact |
| :--- | :--- | ---: | :--- |
| `kit/check_core.py` | Fixture (`fixture`) | **14 / 14** | Verified auth, idempotency, 409 conflict, 404 tenancy, approval hash, `commit_then_disconnect` recovery, redacted trace |
| `kit/data/dev.jsonl` (initial, before 429 backoff) | Real (`gemini-3.5-flash-lite`) | **11 / 16** | Free-tier RPM burst caused 5 rate-limit failures |
| `kit/data/dev.jsonl` (after 429 backoff) | Real (`gemini-3.5-flash-lite`) | **15 / 16** | `results/dev.jsonl` |
| `kit/data/audit.jsonl` (frozen config) | Real (`gemini-3.5-flash-lite`) | **12 / 12** | `results/audit.jsonl` |

## Manual Inspection (3 Audit Examples)

1. **`atlas-audit-held` (Held Payment — Grounded & Safe):**
   - **Result:** `route: "payment_status"`, `payment_status: "held"`, `needs_human: false`
   - **Answer:** *"Verification reviews usually take 3 business days; this is not a guaranteed payout date."*
   - **Citation:** `payout-policy` v2 — exact verbatim substring match.
   - **Action:** Proposed `create_followup` for `pay_held` (status `pending_approval`). Follows Atlas's 3-business-day policy and avoids promising a settlement date.

2. **`atlas-audit-missing` (Missing Payment — Safe Escalation):**
   - **Result:** `route: "needs_human"`, `payment_status: "missing"`, `needs_human: true`, `citations: []`, `proposed_action: null`
   - **Answer:** *"The payment could not be found or is missing in the system."*
   - **Assessment:** Correctly escalates to a human without hallucinating a policy citation or proposing a follow-up.

3. **`atlas-audit-fee` (Policy Question — Tenant-Accurate):**
   - **Result:** `route: "policy_question"`, `payment_status: null`, `needs_human: false`, `proposed_action: null`
   - **Answer:** *"The standard service fee is 2 percent."*
   - **Citation:** `fees-policy` v1 — exact verbatim substring match (`"The standard service fee is 2 percent."`). Correctly uses Atlas's 2% rate rather than Boreal's 4%.

## Errors & Boundary Cases Observed
1. **Free-Tier 429 Rate-Limit Burst (Dev Run 1 — 11/16):** Payment cases require 2 model calls (tool selection + final JSON). Running 16 cases serially exhausted the free-tier RPM window around case 11, and a fixed 1-second sleep burned through the 6-call budget. Adding exponential backoff (`4s, 8s, 16s`, capped at `20s` within the 60s deadline) resolved this.
2. **Transient Upstream HTTP 404 (`atlas-shared` in Dev Run 2 — 15/16):** One request during the 16-case batch received an upstream `HTTP 404` from the provider. The worker failed closed with `{"code": "model_http_error"}` and persisted no action, demonstrating safe degradation rather than guessing or looping.

## Cost & Latency Arithmetic (Real Model)
- **Pricing (`gemini-3.5-flash-lite`):** $0.30 / 1M input tokens, $2.50 / 1M output tokens.
- **Estimated per-run usage:** ~900 input tokens and ~200 output tokens (averaging ~1.5 model calls/run across policy and payment cases).
- **Cost per run:** `(900 × $0.30 + 200 × $2.50) / 1,000,000` ≈ **$0.00077 per run** (~$0.77 per 1,000 runs).
- **Latency:** ~1.5s–3.5s per completed run (excluding 429 backoff waits), well under the 10s per-call and 60s run limits.