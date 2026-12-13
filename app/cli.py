"""CLI: python -m app.cli "What is the exit load on HDFC ELSS?" """

from __future__ import annotations

import argparse
import json
import sys

from app.services.orchestrator import Orchestrator


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the HDFC MF facts-only assistant.")
    parser.add_argument("question")
    parser.add_argument("--session", default=None)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    result = Orchestrator().answer(args.question, session_id=args.session, debug=args.debug)
    payload = result.payload.as_dict()
    if args.debug:
        payload["trace"] = result.trace
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if payload.get("citation"):
        print(f"\nSource: {payload['citation']['title']} — {payload['citation']['url']}")
    if payload.get("last_updated"):
        print(f"Last updated from sources: {payload['last_updated']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    main()
