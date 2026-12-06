import json
import re
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from app.db import append_trace, init_schema, pool
from app.seed import seed
from app.security import authenticate, compute_input_hash, redact_obj

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_BODY_BYTES = 65536

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_schema()
    seed()
    yield
    pool.close()

app = FastAPI(lifespan=lifespan)

def err(status_code: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
        headers=headers,
    )

async def parse_json_body(request: Request) -> tuple[dict | None, JSONResponse | None]:
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        return None, err(413, "payload_too_large", "Request body exceeds 64 KiB.")
    try:
        body = json.loads(raw)
    except (ValueError, TypeError):
        return None, err(400, "invalid_json", "Body must be valid JSON.")
    if not isinstance(body, dict):
        return None, err(400, "invalid_schema", "Body must be a JSON object.")
    return body, None

@app.get("/healthz")
def healthz():
    try:
        with pool.connection() as conn:
            conn.execute("SELECT 1 FROM runs LIMIT 1")
        return {"ready": True}
    except Exception:
        return JSONResponse(status_code=503, content={"ready": False})

@app.post("/v1/runs")
async def create_run(request: Request, authorization: str | None = Header(default=None)):
    auth = authenticate(authorization)
    if not auth:
        return err(401, "unauthorized", "Invalid or missing bearer token.")
    tenant_id, role, actor_id = auth

    body, parse_err = await parse_json_body(request)
    if parse_err:
        return parse_err

    allowed_keys = {"request_id", "message", "payment_id"}
    if set(body.keys()) - allowed_keys:
        return err(400, "unknown_fields", "Unknown fields are not allowed.")

    req_id = body.get("request_id")
    msg = body.get("message")
    has_pid = "payment_id" in body
    pid = body.get("payment_id") if has_pid else None

    if not isinstance(req_id, str) or not ID_RE.match(req_id):
        return err(400, "invalid_request_id", "request_id must match ^[A-Za-z0-9_-]{1,64}$.")
    if not isinstance(msg, str) or not msg.strip() or len(msg) > 12000:
        return err(400, "invalid_message", "message must be a nonempty string up to 12,000 chars.")
    if "\x00" in msg:
        return err(400, "invalid_message", "message must not contain NUL characters.")
    if has_pid:
        if not isinstance(pid, str) or not ID_RE.match(pid):
            return err(400, "invalid_payment_id", "payment_id must be a nonempty ASCII ID up to 64 chars.")

    input_hash = compute_input_hash(msg, has_pid, pid)
    new_run_id = f"r_{uuid.uuid4().hex}"

    try:
        with pool.connection() as conn:
            inserted = conn.execute(
                """
                INSERT INTO runs (run_id, tenant_id, request_id, input_hash, message, payment_id, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'queued')
                ON CONFLICT (tenant_id, request_id) DO NOTHING
                RETURNING run_id, status
                """,
                (new_run_id, tenant_id, req_id, input_hash, msg, pid),
            ).fetchone()

            if inserted:
                append_trace(conn, inserted["run_id"], "run_created", {
                    "tenant_id": tenant_id,
                    "actor_id": actor_id,
                    "role": role,
                    "request_id": req_id,
                    "has_payment_id": has_pid,
                })
                conn.commit()
                return JSONResponse(status_code=202, content={"run_id": inserted["run_id"], "status": inserted["status"]})

            existing = conn.execute(
                "SELECT run_id, status, input_hash FROM runs WHERE tenant_id = %s AND request_id = %s",
                (tenant_id, req_id),
            ).fetchone()
            conn.commit()
            if existing["input_hash"] != input_hash:
                return err(409, "idempotency_conflict", "request_id already used with different inputs.")
            return JSONResponse(status_code=200, content={"run_id": existing["run_id"], "status": existing["status"]})
    except Exception:
        return err(503, "storage_unavailable", "Unable to durably admit run.", headers={"Retry-After": "2"})

@app.get("/v1/runs/{run_id}")
def get_run(run_id: str, authorization: str | None = Header(default=None)):
    auth = authenticate(authorization)
    if not auth:
        return err(401, "unauthorized", "Invalid or missing bearer token.")
    tenant_id, _, _ = auth

    with pool.connection() as conn:
        run = conn.execute(
            "SELECT run_id, status, result, error FROM runs WHERE run_id = %s AND tenant_id = %s",
            (run_id, tenant_id),
        ).fetchone()
        if not run:
            return err(404, "not_found", "Run not found.")

        act = conn.execute(
            "SELECT action_id, payload_hash, status, receipt FROM actions WHERE run_id = %s AND tenant_id = %s",
            (run_id, tenant_id),
        ).fetchone()

    action_obj = None
    if act:
        action_obj = {
            "action_id": act["action_id"],
            "payload_hash": act["payload_hash"],
            "status": act["status"],
        }
        if act["status"] == "completed" and act["receipt"] is not None:
            action_obj["receipt"] = act["receipt"]

    return {
        "run_id": run["run_id"],
        "status": run["status"],
        "result": run["result"],
        "action": action_obj,
        "error": run["error"],
    }

@app.post("/v1/runs/{run_id}/approve")
async def approve_action(run_id: str, request: Request, authorization: str | None = Header(default=None)):
    auth = authenticate(authorization)
    if not auth:
        return err(401, "unauthorized", "Invalid or missing bearer token.")
    tenant_id, role, actor_id = auth

    body, parse_err = await parse_json_body(request)
    if parse_err:
        return parse_err

    if set(body.keys()) != {"action_id", "payload_hash"}:
        return err(400, "invalid_schema", "Body must contain exactly action_id and payload_hash.")
    action_id = body["action_id"]
    payload_hash = body["payload_hash"]
    if not isinstance(action_id, str) or not action_id or not isinstance(payload_hash, str) or not payload_hash:
        return err(400, "invalid_schema", "action_id and payload_hash must be nonempty strings.")

    with pool.connection() as conn:
        run = conn.execute(
            "SELECT run_id, status FROM runs WHERE run_id = %s AND tenant_id = %s",
            (run_id, tenant_id),
        ).fetchone()
        if not run:
            return err(404, "not_found", "Run not found.")
        if role != "reviewer":
            return err(403, "forbidden", "Only a reviewer may approve actions.")

        act = conn.execute(
            "SELECT * FROM actions WHERE run_id = %s AND tenant_id = %s FOR UPDATE",
            (run_id, tenant_id),
        ).fetchone()
        if not act:
            return err(409, "no_action", "Run has no approvable action.")
        if act["action_id"] != action_id or act["payload_hash"] != payload_hash:
            return err(409, "payload_mismatch", "action_id or payload_hash does not match.")

        if act["status"] in ("approved", "executing", "completed"):
            conn.commit()
            return JSONResponse(
                status_code=200,
                content={"action_id": act["action_id"], "payload_hash": act["payload_hash"], "status": act["status"]},
            )
        if act["status"] != "pending_approval":
            return err(409, "invalid_state", f"Action in state {act['status']} cannot be approved.")

        conn.execute(
            """
            UPDATE actions
            SET status = 'approved', approved_by = %s, approved_role = %s, approved_at = NOW(), updated_at = NOW()
            WHERE action_id = %s
            """,
            (actor_id, role, action_id),
        )
        append_trace(conn, run_id, "action_approved", {
            "action_id": action_id,
            "approved_by": actor_id,
            "approved_role": role,
            "payload_hash": payload_hash,
        })
        conn.commit()

    return JSONResponse(
        status_code=202,
        content={"action_id": action_id, "payload_hash": payload_hash, "status": "approved"},
    )

@app.get("/v1/runs/{run_id}/trace")
def get_trace(run_id: str, authorization: str | None = Header(default=None)):
    auth = authenticate(authorization)
    if not auth:
        return err(401, "unauthorized", "Invalid or missing bearer token.")
    tenant_id, _, _ = auth

    with pool.connection() as conn:
        run = conn.execute(
            "SELECT run_id FROM runs WHERE run_id = %s AND tenant_id = %s",
            (run_id, tenant_id),
        ).fetchone()
        if not run:
            return err(404, "not_found", "Run not found.")
        rows = conn.execute(
            "SELECT sequence, type, at, data FROM trace_events WHERE run_id = %s ORDER BY sequence ASC",
            (run_id,),
        ).fetchall()

    events = [
        {
            "sequence": r["sequence"],
            "type": r["type"],
            "at": r["at"].isoformat().replace("+00:00", "Z"),
            "data": redact_obj(r["data"]),
        }
        for r in rows
    ]
    return {"run_id": run_id, "events": events}