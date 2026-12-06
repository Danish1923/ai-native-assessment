# AI Usage Disclosure

## Tools Used
- **Gemini** was used for architecture planning, drafting FastAPI/PostgreSQL/worker staructure, debugging environment issues, and drafting documentation structure.

## Important Errors Caught & Fixed
1. **Pytest Module Resolution (`ModuleNotFoundError: No module named 'app'`):** The generated `Makefile` invoked `pytest -v tests/` directly, which failed inside the container because `/workspace` was not on `sys.path`. Fixed by switching to `python -m pytest -v tests/`.
2. **Deprecated Model ID (`HTTP 404` on `gemini-2.5-flash`):** Initial real-model testing failed 16/16 with HTTP 404 because `gemini-2.5-flash` was unavailable for new API keys. Diagnosed by querying the endpoint directly from inside the worker container and switched to `gemini-3.5-flash-lite`.
3. **Rate-Limit Backoff Exhausting Run Budget:** The initial worker used a flat 1-second sleep when `Retry-After` was absent, causing 5/16 dev cases to fail under free-tier RPM limits. Updated `app/worker.py` to use bounded exponential backoff (`4s, 8s, 16s`, capped at `20s`) while still honoring the 60-second run deadline.

## Verification
- Ran `python -m pytest -v tests/` inside the `api` container (5/5 unit tests passing).
- Ran `python kit/check_core.py` in fixture mode (14/14 passing, including auth, idempotency, 409 conflict, 404 tenancy, approval hash binding, `commit_then_disconnect` recovery, and trace redaction).
- Ran `python kit/evaluate.py` in real-model mode on `dev.jsonl` (15/16) and frozen `audit.jsonl` (12/12), then manually inspected answers and citations against `kit/data/documents.json`.
