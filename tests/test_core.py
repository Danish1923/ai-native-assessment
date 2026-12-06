from app.security import compute_action_hash, compute_input_hash, redact_obj
from app.worker import validate_result

SAMPLE_DOCS = [
    {
        "tenant_id": "atlas",
        "document_id": "payout-policy",
        "version": 2,
        "status": "active",
        "authority": "policy",
        "text": "Held means verification is outstanding; do not promise a settlement date.",
    }
]

def test_input_hash_distinguishes_absent_vs_present():
    h1 = compute_input_hash("hello", False, None)
    h2 = compute_input_hash("hello", True, "pay_held")
    assert h1 != h2

def test_action_hash_is_deterministic_64_hex():
    h1 = compute_action_hash("atlas", "create_followup", "pay_held", "Verification needed")
    h2 = compute_action_hash("atlas", "create_followup", "pay_held", "Verification needed")
    assert h1 == h2 and len(h1) == 64

def test_validate_result_rejects_paid_followup():
    bad = {
        "route": "payment_status",
        "answer": "Payment is paid.",
        "citations": [{"document_id": "payout-policy", "version": 2, "quote": "Held means verification is outstanding;"}],
        "payment_status": "paid",
        "proposed_action": {"type": "create_followup", "payment_id": "pay_paid", "reason": "test"},
        "needs_human": False,
    }
    res, err = validate_result(bad, "pay_paid", "paid", SAMPLE_DOCS)
    assert res is None and err == "paid_payment_cannot_propose_action"

def test_validate_result_rejects_ungrounded_citation():
    bad = {
        "route": "policy_question",
        "answer": "Fee is 2%.",
        "citations": [{"document_id": "payout-policy", "version": 2, "quote": "Made up quote"}],
        "payment_status": None,
        "proposed_action": None,
        "needs_human": False,
    }
    res, err = validate_result(bad, None, None, SAMPLE_DOCS)
    assert res is None and err == "citation_not_grounded"

def test_redaction_strips_secrets():
    out = redact_obj({"header": "Bearer atlas-reviewer-key", "key": "kit-tool-token"})
    assert "atlas-reviewer-key" not in str(out)
    assert "kit-tool-token" not in str(out)