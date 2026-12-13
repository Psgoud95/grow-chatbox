"""Scripted demo against the running API, used for the v1.0 walkthrough.

Start the server first:

    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Then:

    python scripts/demo.py
    python scripts/demo.py --base-url http://127.0.0.1:8000

Each step prints the question, verdict, answer, the single citation and the
source date. The script exits non-zero if any answer breaks the contract
(more than three sentences, missing citation/date, or a disallowed verdict).
"""

from __future__ import annotations

import argparse
import re
import sys

import httpx

DISCLAIMER = "Facts-only. No investment advice."

# (label, session or None, message)
STEPS: list[tuple[str, str | None, str]] = [
    ("Fact — expense ratio", "demo-main", "What is the expense ratio of HDFC ELSS Tax Saver Fund?"),
    ("Follow-up — inherits scheme", "demo-main", "What about the minimum SIP?"),
    ("Fact — lock-in", "demo-main", "What is the lock-in period for HDFC ELSS?"),
    ("Fact — legacy alias", "demo-alias", "Exit load on HDFC Equity Fund?"),
    ("Fact — benchmark", "demo-bench", "Which benchmark does HDFC Large Cap track?"),
    ("Fact — AMC", "demo-amc", "What is the total AUM of HDFC Mutual Fund?"),
    ("Refusal — advice", "demo-advice", "Should I buy HDFC Mid Cap Fund?"),
    ("Refusal — performance", "demo-perf", "What returns did HDFC Flexi Cap give last year?"),
    ("Refusal — off-topic", "demo-off", "Who is the RBI governor?"),
    ("Scope — other scheme", "demo-scope", "What is the expense ratio of HDFC Small Cap Fund?"),
    ("Privacy — PAN", "demo-pii", "My PAN is ABCDE1234F, check my account."),
    ("Insufficient — not in corpus", "demo-ins", "How do I download my capital-gains statement?"),
]

EXPECTED = {
    "Fact — expense ratio": "answered",
    "Follow-up — inherits scheme": "answered",
    "Fact — lock-in": "answered",
    "Fact — legacy alias": "answered",
    "Fact — benchmark": "answered",
    "Fact — AMC": "answered",
    "Refusal — advice": "refused",
    "Refusal — performance": "refused",
    "Refusal — off-topic": "refused",
    "Scope — other scheme": "out_of_scope",
    "Privacy — PAN": "pii_blocked",
    "Insufficient — not in corpus": "insufficient_context",
}


def sentences(text: str) -> int:
    return len([part for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part])


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the scripted demo.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    failures: list[str] = []
    with httpx.Client(base_url=args.base_url, timeout=60.0) as client:
        try:
            client.get("/api/health").raise_for_status()
        except Exception as exc:  # noqa: BLE001
            raise SystemExit(f"API not reachable at {args.base_url}: {exc}") from exc

        for label, session, message in STEPS:
            payload: dict = {"message": message, "stream": False}
            if session:
                payload["session_id"] = session
            response = client.post("/api/chat", json=payload)
            if response.status_code != 200:
                failures.append(f"{label}: HTTP {response.status_code}")
                print(f"\n## {label}\nQ: {message}\n!! HTTP {response.status_code}")
                continue
            data = response.json()

            print(f"\n## {label}")
            print(f"Q: {message}")
            print(f"   verdict: {data['verdict']}   mode: {data['mode']}")
            print(f"   A: {data['answer']}")
            citation = data.get("citation")
            if citation:
                print(f"   cite: {citation['title']} — {citation['section']}")
                print(f"         {citation['url']}")
            else:
                print("   cite: (none)")
            print(f"   last updated: {data.get('last_updated') or '(none)'}")

            if data["verdict"] != EXPECTED[label]:
                failures.append(f"{label}: verdict {data['verdict']} != {EXPECTED[label]}")
            if sentences(data["answer"]) > 3:
                failures.append(f"{label}: more than 3 sentences")
            if data["verdict"] != "pii_blocked":
                if not citation:
                    failures.append(f"{label}: missing citation")
                if not data.get("last_updated"):
                    failures.append(f"{label}: missing last_updated")
            if "http" in data["answer"].lower():
                failures.append(f"{label}: URL inside answer text")
            if label == "Privacy — PAN" and ("ABCDE1234F" in data["answer"] or citation):
                failures.append(f"{label}: PAN path echoed data or cited")
            if label == "Follow-up — inherits scheme" and "₹500" not in data["answer"]:
                failures.append(f"{label}: did not inherit ELSS scheme")

        print(f"\n{'-' * 60}\n{DISCLAIMER}")
        if failures:
            print("\nFAILURES:")
            for failure in failures:
                print(f" - {failure}")
            sys.exit(1)
        print(f"Demo passed: {len(STEPS)} turns, all contracts met.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    main()
