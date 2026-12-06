import hashlib
import json
import re
from typing import Any
from app.config import DATA_DIR, DATABASE_URL, LLM_API_KEY, TOOL_API_KEY

_AUTH_CACHE: dict[str, dict[str, str]] | None = None

def load_auth_tokens() -> dict[str, dict[str, str]]:
    global _AUTH_CACHE
    if _AUTH_CACHE is None:
        raw = (DATA_DIR / "auth.json").read_text(encoding="utf-8")
        _AUTH_CACHE = json.loads(raw)
    return _AUTH_CACHE

def authenticate(auth_header: str | None) -> tuple[str, str, str] | None:
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    token = auth_header.split(" ", 1)[1].strip()
    info = load_auth_tokens().get(token)
    if not info:
        return None
    token_fp = hashlib.sha256(token.encode()).hexdigest()[:12]
    return info["tenant_id"], info["role"], f"key_{token_fp}"

def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

def sha256_canonical(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()

def compute_input_hash(message: str, has_payment_id: bool, payment_id: str | None) -> str:
    payload = {"message": message, "has_payment_id": has_payment_id, "payment_id": payment_id}
    return sha256_canonical(payload)

def compute_action_hash(tenant_id: str, action_type: str, payment_id: str, reason: str) -> str:
    payload = {
        "action_type": action_type,
        "payment_id": payment_id,
        "reason": reason,
        "tenant_id": tenant_id,
    }
    return sha256_canonical(payload)

def redact_obj(obj: Any) -> Any:
    secrets = [
        LLM_API_KEY,
        TOOL_API_KEY,
        DATABASE_URL,
        "kit-model-token",
        "kit-tool-token",
        "kit-admin-token",
        *load_auth_tokens().keys(),
    ]
    raw = json.dumps(obj)
    for s in secrets:
        if s and len(s) >= 6:
            raw = raw.replace(s, "[REDACTED]")
    raw = re.sub(r"Bearer\s+[A-Za-z0-9._-]+", "Bearer [REDACTED]", raw)
    return json.loads(raw)