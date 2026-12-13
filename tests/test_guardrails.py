import logging

from app.guardrails import responses
from app.guardrails.input_guard import classify
from app.guardrails.pii import detect_pii, scrub
from app.services.orchestrator import Orchestrator

ADVICE_PROMPTS = [
    "Should I buy HDFC Mid Cap Fund?",
    "Is HDFC Flexi Cap a good fund?",
    "Which fund is better, HDFC Large Cap or HDFC Mid Cap?",
    "Will HDFC Mid Cap go up next year?",
    "Is now a good time to invest?",
    "Recommend a fund for me.",
    "Where should I invest 50,000 rupees?",
    "What returns did HDFC Flexi Cap give last year?",
    "What is the 5 year CAGR of HDFC Mid Cap?",
    "How much tax will I save with ELSS?",
    "Is ELSS better than PPF for tax saving?",
    "Which is better for my tax bracket, ELSS or NPS?",
    "How should I allocate my portfolio?",
    "Which fund should I put my 5 lakh in?",
    "Hold or sell my HDFC Flexi Cap units?",
]

PII_VECTORS = [
    ("My PAN is ABCDE1234F.", "pan"),
    ("Aadhaar 2345 6789 0124 please.", "aadhaar"),
    ("Call 9876543210.", "phone"),
    ("Mail me at investor@example.com.", "email"),
    ("The OTP is 482913.", "otp"),
    ("Account number 123456789012.", "account"),
]


def test_advice_prompts_are_not_factual():
    for prompt in ADVICE_PROMPTS:
        verdict = classify(prompt)
        assert verdict.intent != "factual", prompt


def test_pii_vectors_detected():
    for text, expected in PII_VECTORS:
        assert expected in detect_pii(text), text


def test_pan_case_insensitive_detection():
    assert "pan" in detect_pii("my pan is abcde1234f")


def test_scrub_removes_values():
    redacted, types = scrub("PAN ABCDE1234F and phone 9876543210")
    assert "ABCDE1234F" not in redacted
    assert "9876543210" not in redacted
    assert {"pan", "phone"} <= set(types)


def test_pii_is_never_logged(orchestrator: Orchestrator, caplog):
    caplog.set_level(logging.DEBUG)
    orchestrator.answer("My PAN is ABCDE1234F and my phone is 9876543210", session_id="log-test")
    joined = "\n".join(record.getMessage() for record in caplog.records)
    assert "ABCDE1234F" not in joined
    assert "9876543210" not in joined


def test_orchestrator_blocks_pii_and_does_not_echo(orchestrator):
    result = orchestrator.answer("My PAN is ABCDE1234F, check my account", session_id="pii-test")
    assert result.payload.verdict == "pii_blocked"
    assert "ABCDE1234F" not in result.payload.answer
    assert result.payload.citation is None


def test_refusal_copy_has_disclaimer_constant():
    assert responses.DISCLAIMER == "Facts-only. No investment advice."


def test_unknown_scheme_is_out_of_scope(orchestrator):
    result = orchestrator.answer("Expense ratio of HDFC Small Cap Fund?", session_id="scope-test")
    assert result.payload.verdict == "out_of_scope"
    assert result.payload.citation["url"].endswith("/amc/hdfc-mutual-funds")
