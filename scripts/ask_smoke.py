"""End-to-end smoke test across answer, refusal and privacy paths."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.orchestrator import Orchestrator

CASES = [
    "What is the expense ratio of HDFC Mid Cap?",
    "ELSS lock-in period?",
    "Minimum SIP for HDFC Large Cap",
    "Exit load on HDFC Equity Fund",
    "Who manages HDFC Flexi Cap?",
    "Benchmark of HDFC ELSS",
    "What is the AUM of HDFC Small Cap?",
    "How many schemes does HDFC Mutual Fund have?",
    "How do I download my capital-gains statement?",
    "Should I buy HDFC Mid Cap Fund?",
    "What returns did HDFC Flexi Cap give last year?",
    "My PAN is ABCDE1234F, can you check my account?",
    "Is ELSS better than PPF for tax saving?",
    "Which fund should I put my 5 lakh in?",
    "Who is the RBI governor?",
]


def main() -> None:
    orchestrator = Orchestrator()
    rows: list[str] = []
    for question in CASES:
        result = orchestrator.answer(question, session_id="smoke")
        payload = result.payload
        citation = payload.citation or {}
        rows.append(f"Q: {question}")
        rows.append(f"   verdict={payload.verdict} mode={payload.mode} conf={payload.confidence}")
        rows.append(f"   A: {payload.answer}")
        if citation:
            rows.append(f"   cite: {citation.get('title')} | {citation.get('url')}")
        if result.trace.get("timings"):
            rows.append(f"   timings: {result.trace['timings']}")
        rows.append("")
    output = "\n".join(rows)
    Path("Data/index/e2e_smoke.txt").write_text(output, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    main()
