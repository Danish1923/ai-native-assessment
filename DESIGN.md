# Scaling to 1 Million Requests per Day

## Traffic & Peak Assumption
One million requests/day averages **11.6 requests/second**. Support traffic is diurnal and bursty (e.g., payout release windows), so I design for a **5× peak factor: ~58 requests/second** sustained, with short spikes up to 100 req/s.

## Model Concurrency & Token Cost
Assuming ~50% of requests are payment lookups (2 model calls) and ~50% are policy questions (1 model call), average load is **1.5 model calls/run** (~17.4 calls/s average, **~87 calls/s at 5× peak**). With a 1.5s average LLM round-trip, Little's Law requires **~130 concurrent in-flight model calls** at peak. A single synchronous worker would immediately fall behind; we would need horizontally scaled async workers (e.g., 10–15 worker replicas running 15–20 async coroutines each) and a paid-tier provider quota with provisioned throughput.

At ~900 input tokens and ~200 output tokens per run on `gemini-3.5-flash-lite` ($0.30/1M input, $2.50/1M output):
- **Cost per run:** ~$0.00077
- **Daily cost (1M runs):** **~$770/day** (~$23,100/month).

## What Breaks First (Queue & Database Bottlenecks)
1. **PostgreSQL Polling & Write Amplification:** The current worker polls `runs` and `actions` every 150ms using `FOR UPDATE SKIP LOCKED`. At 58 req/s with 10+ workers, every run performs ~8–10 writes (insert run, claim lease, update call counters, append 4–6 trace events, commit result). That is **~500–600 write transactions/second** plus continuous polling contention on the `idx_runs_queue` index.
2. **Trace Table Growth:** `trace_events` grows by ~5 rows/run (5M rows/day, ~150M rows/month). Without partitioning, index maintenance and `COALESCE(MAX(sequence), 0) + 1` lookups will degrade.
3. **Unbounded Queue Admission:** Without admission backpressure, an upstream LLM outage would let `queued` rows pile up until DB disk or connection pools exhaust.

## Key Metrics to Watch
- **Queue depth & oldest queued age** (detect worker starvation or LLM outage early).
- **API ack p95 vs. end-to-end run completion p95** (separate admission health from model latency).
- **LLM error/429 rate & retry ratio** (detect quota exhaustion before deadlines trip).
- **PostgreSQL connection pool saturation, WAL generation rate, and dead tuple bloat** on `runs` and `trace_events`.
- **Action reconciliation rate** (spikes indicate downstream payment/follow-up instability).

## Next Architectural Change
1. **Decouple queue dispatch from PostgreSQL polling:** Keep PostgreSQL as the transactional source of truth (outbox pattern), but push `run_id` / `action_id` notifications over Redis Streams or SQS so workers block on events instead of polling.
2. **Async workers & batched trace writes:** Switch the worker from sync `httpx` to `asyncio` + `psycopg` async pools, buffer trace events per step, and partition `trace_events` daily by `at`.
3. **Admission backpressure:** Reject new runs with `429 Retry-After` when queue depth exceeds a configured SLO ceiling.