# AI engineering assessment pack

Read ASSESSMENT.md first. API_CONTRACT.md is the exact application interface; MODEL_PROTOCOL.md describes the model fixture and real-provider adapter. The kit infrastructure runs, but the application is intentionally yours to implement.

- 20-hour submission window after access preflight; expected core effort 8 to 10 hours, hard stop at 12 focused hours.
- Core 50 points plus optional depth 50 points. See the gate conditions in ASSESSMENT.md.
- Start PostgreSQL and the gateway: `docker compose up -d --build db kit`.
- Use model fixture mode for systems tests, actual-model mode for AI evidence.
- Do not modify kit code or labelled fixtures to make probes pass. You may add your own tests/data separately.
- Fixed kit credentials and fictional data are local assessment fixtures. No actual payment, messaging or account changes occur.
- Optional load checker measures acknowledgement latency only; record worker drain/completion separately.


# Operations Agent — AI-Native Engineering Assessment

## Summary & Time Spent
- **Focused time spent:** ~6.5 hours (within the 8–10 hour core target and 12-hour cap)
- **Machine:** Windows 11 desktop, Docker Desktop (Linux containers), Python 3.12
- **Unfinished / Optional work:** Optional UI and multi-worker load-testing depth tracks were not implemented in order to keep the core backend, tenancy, durability, and real-model grounding clean and verified.

## Architecture
- **`api` (FastAPI, port 8090):** Handles authentication, strict request validation, DB-enforced tenant-scoped idempotency (`UNIQUE (tenant_id, request_id)`), approval transitions, and redacted trace retrieval.
- **`worker` (Python, independently restartable):** Polls PostgreSQL using `FOR UPDATE SKIP LOCKED` with a 20-second lease (`lease_expires_at`). Executes bounded agent loops (max 6 model calls, 3 read-tool calls, 1 repair, 10s call timeout, 60s run deadline) and idempotent external write reconciliation.
- **`db` (PostgreSQL 16):** Durable source of truth for `documents`, `runs`, `actions`, and `trace_events`.
- **`kit` (unchanged fixture gateway, port 8091):** Supplies synthetic payment/follow-up tools and deterministic model fixture for systems testing.

## Core Guarantees
1. **Tenant Isolation:** Auth tokens are resolved server-side from `DATA_DIR/auth.json`. Retrieval filters `WHERE tenant_id = %s AND status = 'active' AND authority = 'policy'`, preventing cross-tenant leaks, superseded policies, and untrusted posts from entering model context.
2. **Durable Admission & Crash Recovery:** `POST /v1/runs` returns `202` only after committing the row and initial trace event. Abandoned leases are reclaimed within 20 seconds (< 30s requirement). Persisted attempt counters prevent crash-induced infinite loops.
3. **Human-in-the-Loop Action Safety:** Proposed `create_followup` actions are frozen with a SHA-256 hash of canonical JSON (`{action_type, payment_id, reason, tenant_id}`). Only a same-tenant `reviewer` can approve. Execution uses a stable `Idempotency-Key` and reconciles via `GET /v1/followups/{key}` on dropped connections.

## How to Run
```bash
cp .env.example .env
docker compose up -d --build
make seed   # or: docker compose exec -T api python -m app.seed
make test   # or: docker compose exec -T api python -m pytest -v tests/
python kit/check_core.py

## Failure / Recovery Drill

Demonstrated worker crash durability by submitting a held-payment run, immediately killing the `worker` container, restarting it, and verifying that the restarted worker reclaimed the lease and completed the run without losing work:

```bash
$RID=$(python -c "import uuid; from kit.client import request; _,b=request('http://localhost:8090','/v1/runs','POST',{'request_id':'drill-'+uuid.uuid4().hex,'message':'Check my held payout.','payment_id':'pay_held'},'atlas-reviewer-key'); print(b['run_id'])")
$ echo "Created run: $RID"
Created run: r_0fa928982bfd422e85c848d29b2387c6

$ docker compose kill worker
[+] kill 1/1
 ✔ Container ai-native-assessment-worker-1 Killed

$ docker compose start worker
[+] start 3/3
 ✔ Container ai-native-assessment-db-1     Healthy
 ✔ Container ai-native-assessment-kit-1    Healthy
 ✔ Container ai-native-assessment-worker-1 Started

$ python -c "from kit.client import wait_run; r=wait_run('http://localhost:8090','$RID','atlas-reviewer-key'); print(r['status'], r['action']['status'])"
succeeded pending_approval